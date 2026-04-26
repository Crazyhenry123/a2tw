import React, { useState } from 'react';
import { Steps, Button, Card, Space, message } from 'antd';

export interface WizardStep {
  title: string;
  description?: string;
  content: React.ReactNode;
  validate?: () => Promise<boolean> | boolean;
}

interface FormWizardProps {
  steps: WizardStep[];
  onFinish: () => void | Promise<void>;
  onCancel?: () => void;
  finishLabel?: string;
  loading?: boolean;
}

export function FormWizard({ steps, onFinish, onCancel, finishLabel = 'Create', loading }: FormWizardProps) {
  const [current, setCurrent] = useState(0);

  const next = async () => {
    const step = steps[current];
    if (step.validate) {
      const valid = await step.validate();
      if (!valid) return;
    }
    setCurrent(current + 1);
  };

  const prev = () => setCurrent(current - 1);

  const handleFinish = async () => {
    const step = steps[current];
    if (step.validate) {
      const valid = await step.validate();
      if (!valid) return;
    }
    await onFinish();
  };

  return (
    <div>
      <Steps
        current={current}
        items={steps.map((s) => ({ title: s.title, description: s.description }))}
        style={{ marginBottom: 32 }}
      />
      <Card style={{ minHeight: 300, marginBottom: 24 }}>{steps[current].content}</Card>
      <Space style={{ display: 'flex', justifyContent: 'flex-end' }}>
        {onCancel && (
          <Button onClick={onCancel}>Cancel</Button>
        )}
        {current > 0 && <Button onClick={prev}>Back</Button>}
        {current < steps.length - 1 && (
          <Button type="primary" onClick={next}>
            Next
          </Button>
        )}
        {current === steps.length - 1 && (
          <Button type="primary" onClick={handleFinish} loading={loading}>
            {finishLabel}
          </Button>
        )}
      </Space>
    </div>
  );
}
