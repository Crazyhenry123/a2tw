import React from 'react';
import { useNavigate } from 'react-router-dom';
import { Card, Form, Input, Button, Typography, message } from 'antd';
import { SafetyCertificateOutlined, LockOutlined, MailOutlined } from '@ant-design/icons';
import { useLogin } from '@a2tw/api-client';
import { useAdminStore } from '../../app/store';

const { Title, Text } = Typography;

interface LoginFormValues {
  email: string;
  password: string;
}

function AdminLoginPage() {
  const navigate = useNavigate();
  const setUser = useAdminStore((s) => s.setUser);
  const login = useLogin();
  const [form] = Form.useForm<LoginFormValues>();

  const handleSubmit = (values: LoginFormValues) => {
    login.mutate(values, {
      onSuccess: (data) => {
        if (data.role_level > 1) {
          message.error("You don't have admin access");
          return;
        }
        setUser({
          user_id: data.user_id,
          email: data.email,
          display_name: data.display_name,
          department: data.department,
          role: data.role,
          role_level: data.role_level,
        });
        message.success('Welcome back, admin!');
        navigate('/admin/dashboard');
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
        background: 'linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%)',
      }}
    >
      <Card
        style={{ width: 420, boxShadow: '0 4px 24px rgba(0,0,0,0.15)' }}
        bordered={false}
      >
        <div style={{ textAlign: 'center', marginBottom: 32 }}>
          <div
            style={{
              width: 64,
              height: 64,
              borderRadius: 16,
              background: 'linear-gradient(135deg, #e74c3c, #c0392b)',
              display: 'inline-flex',
              alignItems: 'center',
              justifyContent: 'center',
              marginBottom: 16,
            }}
          >
            <SafetyCertificateOutlined style={{ fontSize: 32, color: '#fff' }} />
          </div>
          <Title level={3} style={{ margin: 0 }}>
            Admin Portal
          </Title>
          <Text type="secondary">Sign in with administrator credentials</Text>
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
            <Input prefix={<MailOutlined />} placeholder="Admin email address" />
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
              danger
            >
              Sign In as Admin
            </Button>
          </Form.Item>
        </Form>
      </Card>
    </div>
  );
}

export default AdminLoginPage;
