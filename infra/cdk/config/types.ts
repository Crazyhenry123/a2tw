export interface EnvConfig {
  envName: string;
  region: string;
  account?: string;

  vpc: {
    cidr: string;
    maxAzs: number;
    natGateways: number;
    // If set, reuse an existing VPC instead of creating one.
    // Useful when the account is near the per-region VPC quota.
    importVpcId?: string;
    importAvailabilityZones?: string[];
    importPublicSubnetIds?: string[];
    importPrivateSubnetIds?: string[];
    importIsolatedSubnetIds?: string[];
  };

  aurora: {
    minAcu: number;
    maxAcu: number;
    backupRetentionDays: number;
  };

  redis: {
    nodeType: string;
    numNodes: number;
  };

  ecs: {
    cpu: number;
    memoryMiB: number;
    desiredCount: number;
    maxCount: number;
    containerInsights: boolean;
  };

  logs: {
    retentionDays: number;
  };

  alarms: {
    alb5xxThreshold: number;
  };

  frontend: {
    enableCloudFront: boolean;
    priceClass: 'PriceClass_100' | 'PriceClass_200' | 'PriceClass_All';
    allowLocalDevOrigin: boolean;
    localDevOrigin: string;
  };

  alarmEmail?: string;
}
