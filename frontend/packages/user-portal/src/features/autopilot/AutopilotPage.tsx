import React from 'react';
import { Card, Typography } from 'antd';
import { RocketOutlined } from '@ant-design/icons';
import { PageHeader } from '@a2tw/design-system';

const { Text, Paragraph } = Typography;

function AutopilotPage() {
  return (
    <div>
      <PageHeader title="Autopilot" subtitle="AI-driven system inception and design" />
      <Card style={{ textAlign: 'center', padding: 60 }}>
        <RocketOutlined style={{ fontSize: 48, color: '#6366F1', marginBottom: 16 }} />
        <Paragraph style={{ fontSize: 16, fontWeight: 500, marginBottom: 8 }}>
          Autopilot Agent — Coming Soon
        </Paragraph>
        <Text type="secondary" style={{ maxWidth: 480, display: 'inline-block' }}>
          The Autopilot agent will guide you through the inception phase — analyzing requirements,
          suggesting architectures, and bootstrapping your multi-agent system automatically.
        </Text>
      </Card>
    </div>
  );
}

export default AutopilotPage;
