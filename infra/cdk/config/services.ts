// Single source of truth for service metadata used across stacks.
//
// service name = ECR repo suffix = ECS service name (all use hyphens).
// SERVICE_NAME build arg for Docker uses underscores (e.g. core_domain)
// because that matches the Python package directory name under services/.

export interface ServiceSpec {
  name: string;              // hyphen form: used for ECS service, ECR repo, CloudWatch log group
  sourceDir: string;         // underscore form: matches services/<sourceDir>/ on disk
  port: number;
  pathPatterns: string[];    // ALB path-based routing rules
  priority: number;          // ALB listener rule priority (1 = highest)
  healthCheckPath: string;
}

export const SERVICES: ServiceSpec[] = [
  {
    name: 'identity',
    sourceDir: 'identity',
    port: 8001,
    priority: 10,
    pathPatterns: [
      '/api/v1/auth*',
      '/api/v1/profile*',
      '/api/v1/admin*',
      '/api/v1/dept*',
      '/api/v1/internal*',
      '/api/v1/users*',
      '/api/v1/departments*',
      '/api/v1/quotas*',
    ],
    healthCheckPath: '/health',
  },
  {
    name: 'credential',
    sourceDir: 'credential',
    port: 8002,
    priority: 20,
    pathPatterns: ['/api/v1/credentials*', '/api/v1/resources*', '/api/v1/bedrock*'],
    healthCheckPath: '/health',
  },
  {
    name: 'core-domain',
    sourceDir: 'core_domain',
    port: 8003,
    // Priority 6 is above identity (10) so these more-specific dept / admin
    // path patterns beat identity's catch-all '/api/v1/dept*' and
    // '/api/v1/admin*' and route to core-domain. CDK splits our 13 patterns
    // into 3 rules at priorities 6, 7, 8 — all free (/health is at 5).
    priority: 6,
    pathPatterns: [
      '/api/v1/agents*',
      '/api/v1/skills*',
      '/api/v1/tools*',
      '/api/v1/mobs*',
      '/api/v1/workspaces*',
      '/api/v1/data-sources*',
      '/api/v1/mcp-servers*',
      '/api/v1/kb-build*',
      // Dept-gateway router (mounted at /dept on core-domain).
      '/api/v1/dept/gateway*',
      '/api/v1/dept/mcp-selections*',
      '/api/v1/dept/skill-selections*',
      '/api/v1/dept/tools*',
      // Global admin approval router (mounted at /admin on core-domain).
      '/api/v1/admin/dept-tool-approvals*',
    ],
    healthCheckPath: '/health',
  },
  {
    name: 'system-generator',
    sourceDir: 'system_generator',
    port: 8004,
    priority: 40,
    pathPatterns: [
      '/api/v1/sessions*',
      '/api/v1/proposals*',
      '/api/v1/memory*',
      '/api/v1/generator*',
      '/api/v1/tool-coder*',
    ],
    healthCheckPath: '/health',
  },
  {
    name: 'deployment',
    sourceDir: 'deployment',
    port: 8005,
    priority: 50,
    pathPatterns: [
      '/api/v1/deployments*',
      '/api/v1/versions*',
      '/api/v1/operations*',
      '/api/v1/packages*',
      '/api/v1/tool-deploy*',
      '/api/v1/tool-playground*',
    ],
    healthCheckPath: '/health',
  },
  {
    name: 'guardrail',
    sourceDir: 'guardrail',
    port: 8006,
    priority: 60,
    pathPatterns: ['/api/v1/guardrails*', '/api/v1/evaluations*'],
    healthCheckPath: '/health',
  },
  {
    name: 'observability',
    sourceDir: 'observability',
    port: 8007,
    priority: 70,
    pathPatterns: [
      '/api/v1/metrics*',
      '/api/v1/alerts*',
      '/api/v1/notifications*',
      '/api/v1/health-scores*',
      '/api/v1/monitoring*',
    ],
    healthCheckPath: '/health',
  },
  {
    name: 'audit-governance',
    sourceDir: 'audit_governance',
    port: 8008,
    priority: 80,
    pathPatterns: [
      '/api/v1/audit*',
      '/api/v1/usage*',
      '/api/v1/security*',
      '/api/v1/cost*',
      '/api/v1/compliance*',
      '/api/v1/permission-requests*',
      '/api/v1/package-escalations*',
    ],
    healthCheckPath: '/health',
  },
];
