"""PostgreSQL persistence adapter."""

from contextbridge.adapters.outbound.postgres.event_bus import (
    InMemoryEventBus,
    PostgresDurableEventBus,
)
from contextbridge.adapters.outbound.postgres.models import (
    AccountIdentityRow,
    AuditEventRow,
    Base,
    BrokerConnectionRow,
    DashboardSessionRow,
    DeviceTwinMappingRow,
    EventConsumerCheckpointRow,
    EventDeadLetterRow,
    EventOutboxRow,
    InstallationRow,
    IoTAgentConnectionRow,
    MarketplaceSubscriptionSnapshotRow,
    MarketplaceWebhookInboxRow,
    OrganizationGroupMemberRow,
    OrganizationGroupRow,
    OrganizationInvitationRow,
    OrganizationMemberRow,
    OrganizationRow,
    UsageOutboxRow,
    WriteApprovalRequestRow,
)
from contextbridge.adapters.outbound.postgres.repository import (
    InMemoryRepository,
    PostgresRepository,
)

__all__ = [
    "AccountIdentityRow",
    "AuditEventRow",
    "Base",
    "BrokerConnectionRow",
    "DashboardSessionRow",
    "DeviceTwinMappingRow",
    "EventConsumerCheckpointRow",
    "EventDeadLetterRow",
    "EventOutboxRow",
    "InMemoryEventBus",
    "InMemoryRepository",
    "InstallationRow",
    "IoTAgentConnectionRow",
    "MarketplaceSubscriptionSnapshotRow",
    "MarketplaceWebhookInboxRow",
    "OrganizationGroupMemberRow",
    "OrganizationGroupRow",
    "OrganizationInvitationRow",
    "OrganizationMemberRow",
    "OrganizationRow",
    "PostgresDurableEventBus",
    "PostgresRepository",
    "UsageOutboxRow",
    "WriteApprovalRequestRow",
]
