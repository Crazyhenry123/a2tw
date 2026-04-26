"""
unified-dal models — SQLAlchemy 2.0 ORM layer for the Agent2TheWorld platform.

Re-exports every model and the shared ``Base`` so consumers can do::

    from models import Base, User, Agent, MOB, Workspace, ...
"""

# ── Base & Mixins ────────────────────────────────────────────────────────────
from .base import Base, SoftDeleteMixin, TimestampMixin, UUIDMixin

# ── identity schema ──────────────────────────────────────────────────────────
from .identity import (
    QuotaTemplate,
    QuotaUsage,
    ResourceType,
    Role,
    User,
    UserStatus,
)

# ── agents schema ────────────────────────────────────────────────────────────
from .agents import (
    Agent,
    AgentHarness,
    AgentRoleType,
    AgentSkillBinding,
    AgentStatus,
    AgentTemplate,
    AgentToolBinding,
)

# ── skills schema ────────────────────────────────────────────────────────────
from .skills import (
    ApprovalStatus,
    SecurityLevel,
    Skill,
    SkillApproval,
    SkillSource,
    SkillStatus,
    SkillType,
    SkillVersion,
)

# ── tools schema ─────────────────────────────────────────────────────────────
from .tools import (
    Tool,
    ToolApproval,
    ToolApprovalStatus,
    ToolSecurityLevel,
    ToolSource,
    ToolStatus,
    ToolType,
    ToolVersion,
)

# ── mobs schema ──────────────────────────────────────────────────────────────
from .mobs import (
    KBAccessScope,
    MOB,
    MOBHarness,
    MOBKnowledgeBase,
    MOBMember,
    MOBMemoryConfig,
    MOBSandboxConfig,
    MOBStatus,
    NetworkPolicy,
    TopologyType,
)

# ── workspaces schema ────────────────────────────────────────────────────────
from .workspaces import (
    ConcurrencyControl,
    LogLevel,
    ValidationMode,
    Workspace,
    WorkspaceMOB,
    WorkspaceMemoryConfig,
    WorkspaceObservabilityConfig,
    WorkspaceStatus,
    WorkspaceValidationConfig,
)

# ── generator schema ─────────────────────────────────────────────────────────
from .generator import (
    ExpertAgentConfig,
    GenerationSession,
    ProposalStatus,
    SessionStatus,
    SystemProposal,
    SystemType,
)

# ── guardrails schema ────────────────────────────────────────────────────────
from .guardrails import (
    GuardrailConfig,
    GuardrailTemplate,
    GuardrailViolation,
    OwnerType,
    ScopeType,
)

# ── knowledge schema ────────────────────────────────────────────────────────
from .knowledge import (
    KBOwnerType,
    KBSourceType,
    KnowledgeBase,
    KnowledgeBaseStatus,
)

# ── governance schema ────────────────────────────────────────────────────────
from .governance import (
    AlertStatus,
    ComplianceLabel,
    ComplianceScore,
    FindingSeverity,
    IAMPolicyTemplate,
    PermissionRequest,
    PermissionRequestStatus,
    ScanFinding,
    ScanResult,
)

__all__ = [
    # base
    "Base",
    "UUIDMixin",
    "TimestampMixin",
    "SoftDeleteMixin",
    # identity
    "User",
    "UserStatus",
    "Role",
    "QuotaTemplate",
    "QuotaUsage",
    "ResourceType",
    # agents
    "Agent",
    "AgentRoleType",
    "AgentStatus",
    "AgentSkillBinding",
    "AgentToolBinding",
    "AgentHarness",
    "AgentTemplate",
    # skills
    "Skill",
    "SkillType",
    "SkillSource",
    "SecurityLevel",
    "SkillStatus",
    "SkillVersion",
    "SkillApproval",
    "ApprovalStatus",
    # tools
    "Tool",
    "ToolType",
    "ToolSource",
    "ToolSecurityLevel",
    "ToolStatus",
    "ToolVersion",
    "ToolApproval",
    "ToolApprovalStatus",
    # mobs
    "MOB",
    "TopologyType",
    "MOBStatus",
    "MOBMember",
    "MOBKnowledgeBase",
    "KBAccessScope",
    "MOBMemoryConfig",
    "MOBSandboxConfig",
    "NetworkPolicy",
    "MOBHarness",
    # workspaces
    "Workspace",
    "WorkspaceStatus",
    "WorkspaceMOB",
    "WorkspaceMemoryConfig",
    "ConcurrencyControl",
    "WorkspaceValidationConfig",
    "ValidationMode",
    "WorkspaceObservabilityConfig",
    "LogLevel",
    # generator
    "ExpertAgentConfig",
    "GenerationSession",
    "SessionStatus",
    "SystemProposal",
    "SystemType",
    "ProposalStatus",
    # guardrails
    "GuardrailConfig",
    "OwnerType",
    "ScopeType",
    "GuardrailTemplate",
    "GuardrailViolation",
    # knowledge
    "KnowledgeBase",
    "KnowledgeBaseStatus",
    "KBOwnerType",
    "KBSourceType",
    # governance
    "IAMPolicyTemplate",
    "ScanResult",
    "ScanFinding",
    "FindingSeverity",
    "AlertStatus",
    "PermissionRequest",
    "PermissionRequestStatus",
    "ComplianceScore",
    "ComplianceLabel",
]
