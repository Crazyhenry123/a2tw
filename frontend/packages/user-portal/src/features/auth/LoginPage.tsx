import React from 'react';
import { useNavigate } from 'react-router-dom';
import { Card, Form, Input, Button, Typography, message } from 'antd';
import { RobotOutlined, LockOutlined, MailOutlined } from '@ant-design/icons';
import { useLogin } from '@a2tw/api-client';
import { useAppStore } from '../../app/store';

const { Title, Text } = Typography;

interface LoginFormValues {
  email: string;
  password: string;
}

function LoginPage() {
  const navigate = useNavigate();
  const setUser = useAppStore((s) => s.setUser);
  const login = useLogin();
  const [form] = Form.useForm<LoginFormValues>();

  const handleSubmit = (values: LoginFormValues) => {
    login.mutate(values, {
      onSuccess: (data) => {
        setUser({
          user_id: data.user_id,
          email: data.email,
          display_name: data.display_name,
          department: data.department,
          job_title: data.job_title,
          role: data.role,
          role_level: data.role_level,
        });
        message.success('Welcome back!');
        // Route to the appropriate portal based on role
        if (data.role_level === 0) {
          navigate('/admin/dashboard');
        } else if (data.role_level === 1) {
          navigate('/dept/dashboard');
        } else {
          navigate('/dashboard');
        }
      },
      onError: () => {
        message.error('Invalid email or password. Please try again.');
      },
    });
  };

  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'flex',
        justifyContent: 'center',
        alignItems: 'center',
        background: 'linear-gradient(135deg, #0F172A 0%, #1E3A5F 50%, #1B65F1 100%)',
      }}
    >
      <Card
        style={{ width: 420, boxShadow: '0 4px 24px rgba(0,0,0,0.08)' }}
        bordered={false}
      >
        <div style={{ textAlign: 'center', marginBottom: 32 }}>
          <div
            style={{
              width: 64,
              height: 64,
              borderRadius: 16,
              background: 'linear-gradient(135deg, #1B65F1, #6366F1)',
              display: 'inline-flex',
              alignItems: 'center',
              justifyContent: 'center',
              marginBottom: 16,
            }}
          >
            <RobotOutlined style={{ fontSize: 32, color: '#fff' }} />
          </div>
          <Title level={3} style={{ margin: 0 }}>
            Agent2TheWorld
          </Title>
          <Text type="secondary">Sign in to your account</Text>
        </div>

        <Form<LoginFormValues>
          form={form}
          layout="vertical"
          onFinish={handleSubmit}
          requiredMark={false}
          size="large"
        >
          <Form.Item
            name="email"
            rules={[
              { required: true, message: 'Please enter your email' },
              { type: 'email', message: 'Please enter a valid email' },
            ]}
          >
            <Input prefix={<MailOutlined />} placeholder="Email address" />
          </Form.Item>

          <Form.Item
            name="password"
            rules={[{ required: true, message: 'Please enter your password' }]}
          >
            <Input.Password prefix={<LockOutlined />} placeholder="Password" />
          </Form.Item>

          <Form.Item style={{ marginBottom: 0, marginTop: 8 }}>
            <Button
              type="primary"
              htmlType="submit"
              block
              loading={login.isPending}
            >
              Sign In
            </Button>
          </Form.Item>
        </Form>
      </Card>
    </div>
  );
}

export default LoginPage;
