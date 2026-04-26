import { EnvConfig } from './types';

export const devConfig: EnvConfig = {
  envName: 'dev',
  region: process.env.CDK_DEFAULT_REGION || 'us-east-1',
  account: process.env.CDK_DEFAULT_ACCOUNT,

  vpc: {
    cidr: '10.20.0.0/16',
    maxAzs: 2,
    natGateways: 1,
    // VPC is CDK-owned (vpc-0a45fe1171278adcd in deployed stack).
    // Do NOT set importVpcId here — that would make CDK swap every
    // subnet/SG/TG reference from ImportValue to a string literal,
    // forcing full replacement of the ALB, target groups, and SGs.
  },

  aurora: {
    minAcu: 0.5,
    maxAcu: 8,
    backupRetentionDays: 7,
  },

  redis: {
    nodeType: 'cache.t4g.micro',
    numNodes: 1,
  },

  ecs: {
    cpu: 256,
    memoryMiB: 512,
    desiredCount: 1,
    maxCount: 2,
    containerInsights: false,
  },

  logs: {
    retentionDays: 14,
  },

  alarms: {
    alb5xxThreshold: 50,
  },

  frontend: {
    enableCloudFront: true,
    priceClass: 'PriceClass_100',
    allowLocalDevOrigin: true,
    localDevOrigin: 'http://localhost:3000',
  },
};
