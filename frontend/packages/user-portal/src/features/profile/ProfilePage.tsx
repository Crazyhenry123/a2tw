import React, { useState, useEffect } from 'react';
import {
  Card,
  Descriptions,
  Form,
  Input,
  Button,
  Avatar,
  Tag,
  Space,
  Spin,
  message,
} from 'antd';
import { EditOutlined, UserOutlined, SaveOutlined, CloseOutlined } from '@ant-design/icons';
import { useProfile, useUpdateProfile } from '@a2tw/api-client';
import { PageHeader } from '@a2tw/design-system';

function ProfilePage() {
  const { data: profile, isLoading } = useProfile();
  const updateProfile = useUpdateProfile();
  const [editing, setEditing] = useState(false);
  const [form] = Form.useForm<{ display_name: string }>();

  useEffect(() => {
    if (profile) {
      form.setFieldsValue({ display_name: profile.display_name });
    }
  }, [profile, form]);

  const handleSave = (values: { display_name: string }) => {
    updateProfile.mutate(values, {
      onSuccess: () => {
        message.success('Profile updated');
        setEditing(false);
      },
      onError: () => {
        message.error('Failed to update profile');
      },
    });
  };

  const handleCancel = () => {
    form.setFieldsValue({ display_name: profile?.display_name });
    setEditing(false);
  };

  if (isLoading) {
    return (
      <div style={{ display: 'flex', justifyContent: 'center', padding: 80 }}>
        <Spin size="large" />
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title="My Profile"
        subtitle="View and manage your account information"
        extra={
          !editing ? (
            <Button icon={<EditOutlined />} onClick={() => setEditing(true)}>
              Edit
            </Button>
          ) : (
            <Space>
              <Button icon={<CloseOutlined />} onClick={handleCancel}>
                Cancel
              </Button>
              <Button
                type="primary"
                icon={<SaveOutlined />}
                loading={updateProfile.isPending}
                onClick={() => form.submit()}
              >
                Save
              </Button>
            </Space>
          )
        }
      />

      <Card>
        <div style={{ display: 'flex', gap: 32, marginBottom: 32 }}>
          <div style={{ textAlign: 'center' }}>
            <Avatar size={96} icon={<UserOutlined />} style={{ backgroundColor: '#1677ff' }} />
            <div style={{ marginTop: 8, color: '#999', fontSize: 12 }}>
              Upload coming soon
            </div>
          </div>

          <div style={{ flex: 1 }}>
            {editing ? (
              <Form form={form} layout="vertical" onFinish={handleSave}>
                <Form.Item
                  name="display_name"
                  label="Display Name"
                  rules={[{ required: true, message: 'Display name is required' }]}
                >
                  <Input />
                </Form.Item>
              </Form>
            ) : (
              <Descriptions column={1} bordered size="middle">
                <Descriptions.Item label="Display Name">
                  {profile?.display_name}
                </Descriptions.Item>
                <Descriptions.Item label="Email">
                  {profile?.email}
                </Descriptions.Item>
                <Descriptions.Item label="Department">
                  {profile?.department}
                </Descriptions.Item>
                <Descriptions.Item label="Job Title">
                  {profile?.job_title}
                </Descriptions.Item>
                <Descriptions.Item label="Role">
                  {profile?.role_name}
                </Descriptions.Item>
                <Descriptions.Item label="Permissions">
                  {profile?.permissions?.length ? (
                    <Space wrap>
                      {profile.permissions.map((perm) => (
                        <Tag key={perm} color="blue">
                          {perm}
                        </Tag>
                      ))}
                    </Space>
                  ) : (
                    <span style={{ color: '#999' }}>No permissions assigned</span>
                  )}
                </Descriptions.Item>
              </Descriptions>
            )}
          </div>
        </div>

        {editing && (
          <Descriptions column={1} bordered size="middle" title="Read-only fields">
            <Descriptions.Item label="Email">{profile?.email}</Descriptions.Item>
            <Descriptions.Item label="Department">{profile?.department}</Descriptions.Item>
            <Descriptions.Item label="Job Title">{profile?.job_title}</Descriptions.Item>
            <Descriptions.Item label="Role">{profile?.role_name}</Descriptions.Item>
            <Descriptions.Item label="Permissions">
              {profile?.permissions?.length ? (
                <Space wrap>
                  {profile.permissions.map((perm) => (
                    <Tag key={perm} color="blue">
                      {perm}
                    </Tag>
                  ))}
                </Space>
              ) : (
                <span style={{ color: '#999' }}>No permissions assigned</span>
              )}
            </Descriptions.Item>
          </Descriptions>
        )}
      </Card>
    </div>
  );
}

export default ProfilePage;
