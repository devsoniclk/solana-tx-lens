"""
Multi-Agent Swarm Consensus & Threshold Multisig Validator for Solana transactions.
Verifies threshold signatures and BFT consensus certificates before simulation,
preventing execution of unauthorized, under-threshold, or Byzantine-compromised transactions.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Set, Tuple, Union

from . import ed25519


class MultisigVerificationError(Exception):
    """Raised when a transaction does not satisfy threshold or BFT consensus requirements."""

    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.details = details or {}


class MultisigConsensusVerifier:
    """
    Validates that a Solana transaction has received sufficient cryptographic
    authorizations from an agent swarm or multisig committee before pre-flight simulation.
    """

    def __init__(
        self,
        threshold: int = 1,
        total_members: int = 1,
        allowed_signers: Optional[List[str]] = None,
        slashed_members: Optional[List[str]] = None,
        validators: Optional[Dict[str, str]] = None,
        validator_weights: Optional[Dict[str, int]] = None,
    ):
        """
        ``validators`` pins the BFT validator set: agent ID to the hex Ed25519
        public key that agent-witness signs its votes with. With it,
        ``verify_bft_certificate`` checks every precommit signature, ignores
        the weights and quorum the certificate claims, and requires more than
        two thirds of the pinned weight. Without it, the certificate's own
        fields are trusted and the result says the signatures were not checked.
        """
        if threshold < 1:
            raise ValueError("threshold must be at least 1")
        self.threshold = threshold
        self.total_members = max(total_members, threshold)
        self.allowed_signers: Set[str] = set(allowed_signers or [])
        self.slashed_members: Set[str] = set(slashed_members or [])
        self.validators: Dict[str, bytes] = {}
        for agent_id, pubkey_hex in (validators or {}).items():
            try:
                key = bytes.fromhex(str(pubkey_hex).removeprefix("0x"))
            except ValueError:
                key = b""
            if len(key) != ed25519.PUBLIC_KEY_SIZE:
                raise ValueError(f"validator {agent_id!r} needs a 32-byte hex Ed25519 public key")
            self.validators[agent_id] = key
        weights = validator_weights or {}
        unknown = set(weights) - set(self.validators)
        if unknown:
            raise ValueError(f"weights given for validators that are not pinned: {sorted(unknown)}")
        self.validator_weights: Dict[str, int] = {}
        for agent_id in self.validators:
            weight = int(weights.get(agent_id, 1))
            if weight < 1:
                raise ValueError(f"validator {agent_id!r} weight must be at least 1")
            self.validator_weights[agent_id] = weight

    def verify_signers(
        self,
        present_signers: List[str],
        instruction_signers: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Validates present transaction signers against threshold and exclusion lists.
        """
        signers_set = set(present_signers)
        if instruction_signers:
            signers_set.update(instruction_signers)

        # Check for slashed members
        slashed_present = signers_set.intersection(self.slashed_members)
        if slashed_present:
            raise MultisigVerificationError(
                f"Transaction contains signatures from slashed/Byzantine members: {sorted(list(slashed_present))}",
                details={"slashed_signers": sorted(list(slashed_present))},
            )

        # Check against allowed signers if whitelist is configured
        if self.allowed_signers:
            valid_signers = signers_set.intersection(self.allowed_signers)
        else:
            valid_signers = signers_set

        valid_count = len(valid_signers)
        is_satisfied = valid_count >= self.threshold

        result = {
            "is_authorized": is_satisfied,
            "threshold": self.threshold,
            "valid_signatures": valid_count,
            "required_signatures": self.threshold,
            "valid_signers": sorted(list(valid_signers)),
            "slashed_signers_detected": [],
            "timestamp": time.time(),
        }

        if not is_satisfied:
            raise MultisigVerificationError(
                f"Threshold not met: {valid_count}/{self.threshold} required signatures present.",
                details=result,
            )

        return result

    @staticmethod
    def _vote_field(vote: Any, name: str, default: Any = None) -> Any:
        if isinstance(vote, dict):
            return vote.get(name, default)
        return getattr(vote, name, default)

    @staticmethod
    def _signing_payload(vote: Dict[str, Any]) -> bytes:
        """The bytes agent-witness signs for a BFT vote (BFTVote.get_signing_payload)."""
        return (
            f"BFT:{vote['round']}:{vote['vote_type']}:{vote['merkle_root']}:{vote['agent_id']}:"
            f"{str(vote['verdict']).upper()}:{vote['weight']}:{int(vote['timestamp'])}"
        ).encode("utf-8")

    def _signature_ok(self, agent: str, vote: Dict[str, Any]) -> bool:
        pinned = self.validators[agent]
        claimed = str(vote.get("agent_pubkey") or "").removeprefix("0x")
        if claimed and claimed.lower() != pinned.hex():
            return False
        try:
            signature = bytes.fromhex(str(vote.get("signature") or "").removeprefix("0x"))
            payload = self._signing_payload(vote)
        except (KeyError, TypeError, ValueError):
            return False
        return ed25519.verify(pinned, payload, signature)

    def verify_bft_certificate(
        self,
        certificate: Union[Dict[str, Any], Any],
    ) -> Dict[str, Any]:
        """
        Validates an agent-witness BFTConsensusCertificate.

        Only APPROVE precommits for the certificate's own Merkle root and round
        count toward quorum, and no slashed or duplicate validator may vote.
        When a validator set is pinned, the certificate must name its root
        and round, every counted precommit must carry a
        valid Ed25519 signature from its pinned key, weights come from the
        pinned set, and quorum is more than two thirds of the pinned weight
        (or the certificate's threshold, if higher).
        """
        cert = certificate if isinstance(certificate, dict) else certificate.to_dict()
        verify_signatures = bool(self.validators)

        committed_weight = cert.get("committed_weight", 0)
        claimed_quorum = cert.get("quorum_threshold", 0)
        is_finalized = cert.get("is_finalized", False)
        slashed_agents = set(cert.get("slashed_agents", []))
        precommits = cert.get("precommits", [])
        merkle_root = cert.get("merkle_root")
        cert_round = cert.get("round")

        if not is_finalized:
            raise MultisigVerificationError(
                "BFT consensus certificate is not finalized.",
                details={"certificate_id": cert.get("certificate_id")},
            )

        if verify_signatures:
            # Without the certificate's own root and round, signed approvals
            # for different roots or rounds would add up to one quorum.
            for field_name, value in (("merkle_root", merkle_root), ("round", cert_round)):
                if value is None or value == "":
                    raise MultisigVerificationError(
                        f"BFT certificate does not name its {field_name}, so its votes cannot be "
                        "checked against what it finalizes.",
                        details={"missing_field": field_name},
                    )
            total_weight = sum(self.validator_weights.values())
            quorum_threshold = max(int(claimed_quorum or 0), (2 * total_weight) // 3 + 1)
        else:
            if not isinstance(claimed_quorum, int) or claimed_quorum < 1:
                raise MultisigVerificationError(
                    f"BFT certificate has no usable quorum threshold: {claimed_quorum!r}",
                    details={"quorum_threshold": claimed_quorum},
                )
            quorum_threshold = claimed_quorum
            if committed_weight < quorum_threshold:
                raise MultisigVerificationError(
                    f"BFT certificate quorum not met: {committed_weight} < {quorum_threshold}",
                    details={"committed_weight": committed_weight, "quorum_threshold": quorum_threshold},
                )

        valid_precommit_weight = 0
        voted_agents = set()
        counted_agents = []

        for vote in precommits:
            agent = self._vote_field(vote, "agent_id", "")
            if not isinstance(vote, dict):
                vote = vote.to_dict() if hasattr(vote, "to_dict") else {"agent_id": agent}

            if agent in slashed_agents or agent in self.slashed_members:
                raise MultisigVerificationError(
                    f"Byzantine fault: Precommit from slashed validator '{agent}' included in quorum.",
                    details={"slashed_validator": agent},
                )
            if agent in voted_agents:
                raise MultisigVerificationError(
                    f"Equivocation detected: Duplicate vote from validator '{agent}'.",
                    details={"equivocating_validator": agent},
                )
            voted_agents.add(agent)

            if verify_signatures:
                if agent not in self.validators:
                    raise MultisigVerificationError(
                        f"Precommit from validator '{agent}', which is not in the pinned validator set.",
                        details={"unknown_validator": agent},
                    )
                if not self._signature_ok(agent, vote):
                    raise MultisigVerificationError(
                        f"Invalid signature on precommit from validator '{agent}'.",
                        details={"invalid_signature": agent},
                    )

            # Votes that reject, are for another root or round, or are not
            # precommits are valid evidence but do not count toward quorum.
            if str(vote.get("verdict", "APPROVE")).upper() != "APPROVE":
                continue
            if vote.get("vote_type", "PRECOMMIT") != "PRECOMMIT":
                continue
            if merkle_root is not None and vote.get("merkle_root", merkle_root) != merkle_root:
                continue
            if cert_round is not None and vote.get("round", cert_round) != cert_round:
                continue

            weight = self.validator_weights[agent] if verify_signatures else vote.get("weight", 1)
            valid_precommit_weight += weight
            counted_agents.append(agent)

        if valid_precommit_weight < quorum_threshold:
            raise MultisigVerificationError(
                f"Valid precommit weight ({valid_precommit_weight}) < quorum threshold ({quorum_threshold}).",
                details={"valid_weight": valid_precommit_weight, "quorum_threshold": quorum_threshold},
            )

        result = {
            "status": "verified",
            "certificate_id": cert.get("certificate_id"),
            "trajectory_id": cert.get("trajectory_id"),
            "quorum_achieved": True,
            "quorum_threshold": quorum_threshold,
            "committed_weight": valid_precommit_weight if verify_signatures else committed_weight,
            "valid_precommit_weight": valid_precommit_weight,
            "validator_count": len(counted_agents),
            "signatures_verified": verify_signatures,
            "timestamp": time.time(),
        }
        if not verify_signatures:
            result["warning"] = (
                "Vote signatures were not checked because no validator set is pinned; "
                "the certificate's own weights and quorum were trusted."
            )
        return result
