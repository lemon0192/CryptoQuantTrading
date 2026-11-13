"""Release-readiness, audit, recovery, benchmark, migration & manifest package (Phase 9)."""

from __future__ import annotations

from cryptoquanttrading.release.benchmark import (
    BenchmarkStageResult,
    ScaleBenchmarkReport,
    run_scale_benchmark,
)
from cryptoquanttrading.release.integrity_audit import (
    CodebaseAuditFinding,
    CodebaseAuditReport,
    EndToEndAuditResult,
    audit_codebase_invariants,
    run_end_to_end_pipeline_audit,
)
from cryptoquanttrading.release.manifest import (
    ManifestVerificationReport,
    ReleaseManifest,
    ReleaseManifestEntry,
    generate_release_manifest,
    seed_sample_workspace,
    verify_release_manifest,
)
from cryptoquanttrading.release.migration import (
    CURRENT_WORKSPACE_SCHEMA_VERSION,
    OfflineBundleReport,
    QmlResourceReport,
    WorkspaceBackupReport,
    WorkspaceMigrationReport,
    backup_workspace,
    export_offline_bundle,
    import_offline_bundle,
    migrate_workspace,
    verify_packaged_qml_resources,
)
from cryptoquanttrading.release.recovery import (
    RecoveryAuditReport,
    recover_and_verify_workspace,
)

__all__ = [
    "CURRENT_WORKSPACE_SCHEMA_VERSION",
    "BenchmarkStageResult",
    "CodebaseAuditFinding",
    "CodebaseAuditReport",
    "EndToEndAuditResult",
    "ManifestVerificationReport",
    "OfflineBundleReport",
    "QmlResourceReport",
    "RecoveryAuditReport",
    "ReleaseManifest",
    "ReleaseManifestEntry",
    "ScaleBenchmarkReport",
    "WorkspaceBackupReport",
    "WorkspaceMigrationReport",
    "audit_codebase_invariants",
    "backup_workspace",
    "export_offline_bundle",
    "generate_release_manifest",
    "import_offline_bundle",
    "migrate_workspace",
    "recover_and_verify_workspace",
    "run_end_to_end_pipeline_audit",
    "run_scale_benchmark",
    "seed_sample_workspace",
    "verify_packaged_qml_resources",
    "verify_release_manifest",
]
