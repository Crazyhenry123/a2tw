import * as cdk from 'aws-cdk-lib';
import * as cw from 'aws-cdk-lib/aws-cloudwatch';
import * as cwactions from 'aws-cdk-lib/aws-cloudwatch-actions';
import * as elbv2 from 'aws-cdk-lib/aws-elasticloadbalancingv2';
import * as rds from 'aws-cdk-lib/aws-rds';
import * as elasticache from 'aws-cdk-lib/aws-elasticache';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as sns from 'aws-cdk-lib/aws-sns';
import * as subs from 'aws-cdk-lib/aws-sns-subscriptions';
import { Construct } from 'constructs';
import { EnvConfig } from '../config';

export interface MonitoringStackProps extends cdk.StackProps {
  cfg: EnvConfig;
  tags: Record<string, string>;
  alb: elbv2.ApplicationLoadBalancer;
  dbCluster: rds.IDatabaseCluster;
  redis: elasticache.CfnReplicationGroup;
  services: Record<string, ecs.FargateService>;
}

export class MonitoringStack extends cdk.Stack {
  public readonly alarmTopic: sns.Topic;

  constructor(scope: Construct, id: string, props: MonitoringStackProps) {
    super(scope, id, props);
    const { cfg, alb, dbCluster, redis, services } = props;

    this.alarmTopic = new sns.Topic(this, 'AlarmTopic', {
      topicName: `a2tw-${cfg.envName}-alarms`,
      displayName: `A2TW ${cfg.envName} alarms`,
    });
    if (cfg.alarmEmail) {
      this.alarmTopic.addSubscription(new subs.EmailSubscription(cfg.alarmEmail));
    }
    const action = new cwactions.SnsAction(this.alarmTopic);

    // --- ALB alarms ---
    new cw.Alarm(this, 'Alb5xxAlarm', {
      alarmName: `a2tw-${cfg.envName}-alb-5xx`,
      metric: alb.metrics.httpCodeTarget(elbv2.HttpCodeTarget.TARGET_5XX_COUNT, {
        period: cdk.Duration.minutes(5),
        statistic: 'Sum',
      }),
      threshold: cfg.alarms.alb5xxThreshold,
      evaluationPeriods: 1,
      treatMissingData: cw.TreatMissingData.NOT_BREACHING,
    }).addAlarmAction(action);

    // Unhealthy-host metric is emitted per target-group; aggregate across all of them.
    new cw.Alarm(this, 'AlbTargetHealthAlarm', {
      alarmName: `a2tw-${cfg.envName}-alb-unhealthy-hosts`,
      metric: new cw.Metric({
        namespace: 'AWS/ApplicationELB',
        metricName: 'UnHealthyHostCount',
        dimensionsMap: { LoadBalancer: alb.loadBalancerFullName },
        period: cdk.Duration.minutes(5),
        statistic: 'Maximum',
      }),
      threshold: 1,
      evaluationPeriods: 2,
      treatMissingData: cw.TreatMissingData.NOT_BREACHING,
    }).addAlarmAction(action);

    // --- Aurora alarms ---
    new cw.Alarm(this, 'RdsCpuAlarm', {
      alarmName: `a2tw-${cfg.envName}-rds-cpu`,
      metric: dbCluster.metricCPUUtilization({ period: cdk.Duration.minutes(5) }),
      threshold: 85,
      evaluationPeriods: 3,
    }).addAlarmAction(action);

    new cw.Alarm(this, 'RdsConnectionsAlarm', {
      alarmName: `a2tw-${cfg.envName}-rds-connections`,
      metric: dbCluster.metricDatabaseConnections({ period: cdk.Duration.minutes(5) }),
      threshold: cfg.envName === 'prod' ? 400 : 80,
      evaluationPeriods: 3,
    }).addAlarmAction(action);

    // --- Redis evictions ---
    new cw.Alarm(this, 'RedisEvictionsAlarm', {
      alarmName: `a2tw-${cfg.envName}-redis-evictions`,
      metric: new cw.Metric({
        namespace: 'AWS/ElastiCache',
        metricName: 'Evictions',
        dimensionsMap: { ReplicationGroupId: redis.replicationGroupId! },
        period: cdk.Duration.minutes(5),
        statistic: 'Sum',
      }),
      threshold: 100,
      evaluationPeriods: 2,
      treatMissingData: cw.TreatMissingData.NOT_BREACHING,
    }).addAlarmAction(action);

    // --- ECS service CPU alarms (one per service) ---
    for (const [svcName, svc] of Object.entries(services)) {
      new cw.Alarm(this, `Ecs-${svcName}-Cpu`, {
        alarmName: `a2tw-${cfg.envName}-ecs-${svcName}-cpu`,
        metric: svc.metricCpuUtilization({ period: cdk.Duration.minutes(5) }),
        threshold: 90,
        evaluationPeriods: 3,
        treatMissingData: cw.TreatMissingData.NOT_BREACHING,
      }).addAlarmAction(action);
    }

    // --- Dashboard ---
    const dashboard = new cw.Dashboard(this, 'Dashboard', {
      dashboardName: `a2tw-${cfg.envName}`,
    });
    dashboard.addWidgets(
      new cw.GraphWidget({
        title: 'ALB Requests & 5xx',
        left: [alb.metrics.requestCount()],
        right: [
          alb.metrics.httpCodeTarget(elbv2.HttpCodeTarget.TARGET_5XX_COUNT),
          alb.metrics.httpCodeElb(elbv2.HttpCodeElb.ELB_5XX_COUNT),
        ],
        width: 24,
      }),
      new cw.GraphWidget({
        title: 'Aurora CPU / Connections',
        left: [dbCluster.metricCPUUtilization()],
        right: [dbCluster.metricDatabaseConnections()],
        width: 12,
      }),
      new cw.GraphWidget({
        title: 'ALB latency (p95)',
        left: [alb.metrics.targetResponseTime({ statistic: 'p95' })],
        width: 12,
      }),
      ...Object.entries(services).map(([name, svc]) => new cw.GraphWidget({
        title: `ECS — ${name}`,
        left: [svc.metricCpuUtilization()],
        right: [svc.metricMemoryUtilization()],
        width: 8,
      })),
    );

    new cdk.CfnOutput(this, 'AlarmTopicArn', { value: this.alarmTopic.topicArn });
    new cdk.CfnOutput(this, 'DashboardUrl', {
      value: `https://${cfg.region}.console.aws.amazon.com/cloudwatch/home?region=${cfg.region}#dashboards:name=a2tw-${cfg.envName}`,
    });
  }
}
