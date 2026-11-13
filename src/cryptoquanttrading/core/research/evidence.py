"""EvidenceLedger separating verified facts, rumors, interpretations, and counter-evidence (P6-E)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType

from cryptoquanttrading.core.forecasts import Evidence, EvidenceKind
from cryptoquanttrading.core.research.experiments import canonical_sha256
from cryptoquanttrading.domain.models import AvailabilityMode, _utc_aware
from cryptoquanttrading.errors import SimulationError, ValidationError


class LedgerClaimCategory(StrEnum):
    VERIFIED_FACT = "verified_fact"
    UNCONFIRMED_RUMOR = "unconfirmed_rumor"
    INTERPRETATION = "interpretation"
    COUNTER_EVIDENCE = "counter_evidence"


def _non_empty(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{name} must be a non-empty string")
    return value


@dataclass(frozen=True, slots=True)
class EvidenceRecord:
    """Immutable provenance-tagged claim with URL/source, publish time, and observation time."""

    evidence_id: str
    category: LedgerClaimCategory
    source_name: str
    summary: str
    source_url: str | None = None
    snapshot_id: str | None = None
    published_at: datetime | None = None
    observed_at: datetime | None = None
    quantitative_data: Mapping[str, object] = MappingProxyType({})
    refutes_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _non_empty(self.evidence_id, "evidence_id")
        if not isinstance(self.category, LedgerClaimCategory):
            raise ValidationError("category must be a LedgerClaimCategory")
        _non_empty(self.source_name, "source_name")
        _non_empty(self.summary, "summary")
        if self.source_url is not None:
            url = _non_empty(self.source_url, "source_url").strip()
            if not (url.startswith("https://") or url.startswith("http://")):
                raise ValidationError("source_url must start with http:// or https://")
            object.__setattr__(self, "source_url", url)
        if self.snapshot_id is not None:
            _non_empty(self.snapshot_id, "snapshot_id")
        if self.published_at is not None:
            _utc_aware(self.published_at, "published_at")
        if self.observed_at is not None:
            _utc_aware(self.observed_at, "observed_at")
        if (
            self.published_at is not None
            and self.observed_at is not None
            and self.observed_at < self.published_at
        ):
            raise ValidationError("observed_at cannot precede published_at")
        if not isinstance(self.quantitative_data, Mapping):
            raise ValidationError("quantitative_data must be a mapping")
        clean_quant = dict(sorted(self.quantitative_data.items()))
        # Reject floats via canonical encoding guard
        canonical_sha256(clean_quant)
        object.__setattr__(self, "quantitative_data", MappingProxyType(clean_quant))
        object.__setattr__(self, "refutes_ids", tuple(str(r) for r in self.refutes_ids))

    @property
    def has_verifiable_provenance(self) -> bool:
        if self.source_name.strip().lower() in {"unknown", "anonymous", "unverified"}:
            return False
        return self.source_url is not None or self.snapshot_id is not None

    def replay_rejection_reason(
        self,
        as_of: datetime,
        *,
        mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED,
    ) -> str | None:
        """Return None if strictly admissible at `as_of`, else exact reason why blocked."""
        _utc_aware(as_of, "as_of")
        if not isinstance(mode, AvailabilityMode):
            raise ValidationError("mode must be an AvailabilityMode")
        if self.category is LedgerClaimCategory.UNCONFIRMED_RUMOR:
            return "unverified_public_rumor is excluded from strict replay inputs"
        if not self.has_verifiable_provenance:
            return "missing verifiable source_url or snapshot_id"
        if self.published_at is None:
            return "published_at timestamp is unknown"
        if self.published_at > as_of:
            return "published_at exceeds evaluation as_of timestamp"
        if mode is AvailabilityMode.STRICT_OBSERVED:
            if self.observed_at is None:
                return "observed_at timestamp is unknown under strict_observed mode"
            if self.observed_at > as_of:
                return "observed_at exceeds evaluation as_of timestamp"
        elif self.observed_at is not None and self.observed_at > as_of:
            return "observed_at exceeds evaluation as_of timestamp"
        return None

    def is_replay_admissible(
        self,
        as_of: datetime,
        *,
        mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED,
    ) -> bool:
        return self.replay_rejection_reason(as_of, mode=mode) is None

    def to_forecast_evidence(self) -> Evidence:
        """Convert into Phase 3 Forecast `Evidence` preserving category & timestamps."""
        if self.category is LedgerClaimCategory.VERIFIED_FACT:
            kind = (
                EvidenceKind.VERIFIED_MARKET_DATA
                if self.snapshot_id is not None
                else EvidenceKind.VERIFIED_PUBLIC_FACT
            )
        elif self.category is LedgerClaimCategory.UNCONFIRMED_RUMOR:
            kind = EvidenceKind.UNVERIFIED_PUBLIC_RUMOR
        else:
            kind = EvidenceKind.MODEL_INTERPRETATION

        source_label = self.source_name
        if self.source_url:
            source_label = f"{self.source_name} ({self.source_url})"

        return Evidence(
            evidence_id=self.evidence_id,
            kind=kind,
            source=source_label,
            summary=self.summary,
            available_at=self.published_at,
            observed_at=self.observed_at,
            snapshot_id=self.snapshot_id,
        )

    def as_dict(self) -> dict[str, object]:
        return {
            "evidence_id": self.evidence_id,
            "category": self.category.value,
            "source_name": self.source_name,
            "source_url": self.source_url,
            "snapshot_id": self.snapshot_id,
            "published_at": self.published_at.isoformat() if self.published_at else None,
            "observed_at": self.observed_at.isoformat() if self.observed_at else None,
            "summary": self.summary,
            "quantitative_data": {
                k: str(v) if isinstance(v, Decimal) else v
                for k, v in self.quantitative_data.items()
            },
            "refutes_ids": list(self.refutes_ids),
            "has_verifiable_provenance": self.has_verifiable_provenance,
        }


@dataclass(frozen=True, slots=True)
class ExcludedEvidenceRecord:
    """Audit trail entry for an EvidenceRecord blocked from strict replay inputs."""

    record: EvidenceRecord
    reason: str

    def as_dict(self) -> dict[str, object]:
        return {
            "evidence_id": self.record.evidence_id,
            "category": self.record.category.value,
            "reason": self.reason,
        }


class EvidenceLedger:
    """Append-only structured evidence registry preventing rumor/future contamination."""

    def __init__(self, records: Sequence[EvidenceRecord] = ()) -> None:
        self._records: list[EvidenceRecord] = []
        self._by_id: dict[str, EvidenceRecord] = {}
        for rec in records:
            self.append(rec)

    def append(self, record: EvidenceRecord) -> None:
        if not isinstance(record, EvidenceRecord):
            raise ValidationError("record must be an EvidenceRecord")
        existing = self._by_id.get(record.evidence_id)
        if existing is not None:
            if existing != record:
                raise ValidationError(
                    f"conflicting evidence_id '{record.evidence_id}' cannot overwrite existing record"
                )
            return
        self._by_id[record.evidence_id] = record
        self._records.append(record)

    @property
    def records(self) -> tuple[EvidenceRecord, ...]:
        return tuple(self._records)

    def get(self, evidence_id: str) -> EvidenceRecord:
        rec = self._by_id.get(evidence_id)
        if rec is None:
            raise ValidationError(f"evidence_id not found: {evidence_id}")
        return rec

    def by_category(self, category: LedgerClaimCategory) -> tuple[EvidenceRecord, ...]:
        return tuple(r for r in self._records if r.category is category)

    def admissible_for(
        self,
        as_of: datetime,
        *,
        mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED,
    ) -> tuple[EvidenceRecord, ...]:
        """Return only records permitted under strict point-in-time replay at `as_of`."""
        _utc_aware(as_of, "as_of")
        return tuple(r for r in self._records if r.is_replay_admissible(as_of, mode=mode))

    def excluded_for(
        self,
        as_of: datetime,
        *,
        mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED,
    ) -> tuple[ExcludedEvidenceRecord, ...]:
        """Return all excluded items paired with explicit blocking reasons for auditability."""
        _utc_aware(as_of, "as_of")
        out: list[ExcludedEvidenceRecord] = []
        for rec in self._records:
            reason = rec.replay_rejection_reason(as_of, mode=mode)
            if reason is not None:
                out.append(ExcludedEvidenceRecord(record=rec, reason=reason))
        return tuple(out)

    def require_strict_admissible(
        self,
        evidence_ids: Sequence[str],
        as_of: datetime,
        *,
        mode: AvailabilityMode = AvailabilityMode.STRICT_OBSERVED,
    ) -> tuple[EvidenceRecord, ...]:
        """Verify every cited evidence_id exists and is legally admissible at `as_of`."""
        resolved: list[EvidenceRecord] = []
        for eid in evidence_ids:
            rec = self.get(eid)
            reason = rec.replay_rejection_reason(as_of, mode=mode)
            if reason is not None:
                raise SimulationError(
                    f"strict replay blocked evidence '{eid}': {reason}"
                )
            resolved.append(rec)
        return tuple(resolved)

    def as_dict(self) -> dict[str, object]:
        return {
            "total_records": len(self._records),
            "counts_by_category": {
                cat.value: len(self.by_category(cat)) for cat in LedgerClaimCategory
            },
            "records": [r.as_dict() for r in self._records],
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.as_dict(), indent=indent, ensure_ascii=False)
