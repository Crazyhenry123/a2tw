"""AWS Bedrock and AgentCore client wrappers."""

from a2tw_common.clients.aws.bedrock_guardrails import BedrockGuardrailsClient
from a2tw_common.clients.aws.bedrock_models import BedrockModelsClient
from a2tw_common.clients.aws.agentcore_runtime import AgentCoreRuntimeClient
from a2tw_common.clients.aws.agentcore_policy import AgentCorePolicyClient
from a2tw_common.clients.aws.agentcore_evaluations import AgentCoreEvaluationsClient
from a2tw_common.clients.aws.agentcore_memory import AgentCoreMemoryClient
from a2tw_common.clients.aws.agentcore_gateway import AgentCoreGatewayClient
from a2tw_common.clients.aws.agentcore_identity import AgentCoreIdentityClient
from a2tw_common.clients.aws.agentcore_registry import AgentCoreRegistryClient

__all__ = [
    "BedrockGuardrailsClient",
    "BedrockModelsClient",
    "AgentCoreRuntimeClient",
    "AgentCorePolicyClient",
    "AgentCoreEvaluationsClient",
    "AgentCoreMemoryClient",
    "AgentCoreGatewayClient",
    "AgentCoreIdentityClient",
    "AgentCoreRegistryClient",
]
