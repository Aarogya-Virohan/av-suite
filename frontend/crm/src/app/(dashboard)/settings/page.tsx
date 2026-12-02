'use client';

import { orderForSort, useListState, type ListStateConfig } from '../../../lib/list-state';
import { ListToolbar, SortControl } from '../../../components/ui/ListControls';
import React, { useState } from 'react';
import { AppShell } from '../../../components/layout/AppShell';
import { DataTable, Column } from '../../../components/ui/DataTable';
import { AccessRestricted } from '../../../components/ui/AccessRestricted';
import { AuditLog, User } from '../../../types/api';
import { useUsers, useDeleteUser, useResetUserPassword } from '../../../features/users/api';
import { useAuditLogs } from '../../../features/audit/api';
import { useAuthStore } from '../../../store';
import { canAccessModule, hasCapability, usePermissionSubscription } from '../../../config/permissions';
import { Settings as SettingsIcon, IndianRupee, Wrench, Users, FileText, Save, Plus, Loader2, Trash2, Info, RotateCcw, ShieldCheck, KeyRound, UserCircle } from 'lucide-react';
import { toast } from 'sonner';
import {
  CLIENT_TYPE_OPTIONS,
  CLINIC_PROFILE_KEYS,
  type ClientType,
  type LogoBgMode,
  type ClinicProfile,
  useClinicSettings,
  useUpdateClinicSettings,
} from '../../../features/settings/api';
import {
  EMPTY_PROFILE,
  PROFILE_FIELDS,
  type ProfileForm,
  clinicProfileErrors,
} from '../../../features/settings/profile';
import { CLINIC_CODE_PATTERN, formatPatientNumber } from '../../../lib/patientNumber';
import { FeeListPanel } from '../../../features/settings/components/FeeListPanel';
import { AddUserSlideOver } from '../../../features/users/components/AddUserSlideOver';
import { UserToolsSlideOver } from '../../../features/users/components/UserToolsSlideOver';
import { TOOL_KEYS, toolLabel } from '../../../features/users/tools';
import { UserPermissionsSlideOver } from '../../../features/users/components/UserPermissionsSlideOver';
import { JsonViewerSlideOver } from '../../../components/ui/JsonViewerSlideOver';
import {
  Avatar,
  Badge,
  type BadgeTone,
  Button,
  Card,
  FieldLabel,
  PageHeader,
  SegmentGroup,
  SegmentTab,
  inputClass,
} from '../../../components/ui/brand';
import { cn } from '../../../lib/cn';
import { asset } from '../../../lib/hub';
import { LogoLetterheadField } from '../../../features/settings/components/LogoLetterheadField';
import { MyAccountPanel } from '../../../features/account/MyAccountPanel';
import { ResetPasswordSlideOver } from '../../../features/users/components/ResetPasswordSlideOver';

type TabKey = 'clinic' | 'fees' | 'users' | 'audit' | 'account';

/** The AV Suite theme colour (globals.css --brand-navy). Used when a clinic has no colour of its own. */
const THEME_DEFAULT_COLOR = '#0b1238';

const ROLE_TONE: Record<string, BadgeTone> = {
  admin: 'info',
  therapist: 'active',
  front_desk: 'warn',
};

const timestampFormat = new Intl.DateTimeFormat('en-IN', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  hour: 'numeric',
  minute: '2-digit',
});

function formatTimestamp(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : timestampFormat.format(date);
}

function actionTone(action: string): BadgeTone {
  if (action.includes('delete')) return 'danger';
  if (action.includes('update')) return 'warn';
  return 'ok';
}

const AUDIT_LIST: ListStateConfig = {
  prefix: 'audit',
  sorts: ['created', 'action', 'entity'],
  defaultSort: 'created',
  defaultOrder: 'desc',
  orderFor: { created: 'desc', action: 'asc', entity: 'asc' },
  filters: { mine: ['1'] },
  pageSizes: [50],
  defaultSize: 50,
};
const AUDIT_SORT_OPTIONS = [
  { value: 'created', label: 'Time' },
  { value: 'action', label: 'Action' },
  { value: 'entity', label: 'Entity' },
];

// useSearchParams (the audit log's sort and page live in the URL) needs a Suspense boundary.
export default function SettingsPage() {
  return (
    <React.Suspense fallback={null}>
      <SettingsPageContent />
    </React.Suspense>
  );
}

function SettingsPageContent() {
  usePermissionSubscription(); // see Decisions.md D-013
  const userId = useAuthStore((s) => s.userId);

  const canViewClinic = hasCapability('settings.view');
  const canEditClinic = hasCapability('settings.edit');
  const canViewUsers = hasCapability('users.view');
  const canCreateUser = hasCapability('users.create');
  const canDeleteUser = hasCapability('users.delete');
  const canEditPermissions = hasCapability('permissions.edit');
  const canViewAudit = hasCapability('audit.view');
  // Fee list: GET needs invoices.create, writes are admin only (PR #71).
  const canViewFees = hasCapability('invoices.create');
  const isAdmin = useAuthStore((s) => s.role) === 'admin';

  // Default tab is derived each render (capabilities can load after the first
  // render); a user's explicit choice wins while it stays visible.
  const tabs: { key: TabKey; label: string; icon: React.ElementType; visible: boolean }[] = [
    { key: 'clinic', label: 'Clinic & Branding', icon: SettingsIcon, visible: canViewClinic },
    { key: 'fees', label: 'Fee List', icon: IndianRupee, visible: canViewFees },
    { key: 'users', label: 'User Management', icon: Users, visible: canViewUsers },
    { key: 'audit', label: 'Audit Log', icon: FileText, visible: canViewAudit },
    // D-045: every signed-in user can change their own password.
    { key: 'account', label: 'My account', icon: UserCircle, visible: true },
  ];
  const visibleTabs = tabs.filter((t) => t.visible);
  // ?tab=account opens My account directly (staff without Settings access reach it from the sidebar).
  const [selectedTab, setSelectedTab] = useState<TabKey | null>(() =>
    typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('tab') === 'account' ? 'account' : null,
  );
  const activeTab: TabKey | null =
    selectedTab && visibleTabs.some((t) => t.key === selectedTab) ? selectedTab : visibleTabs[0]?.key ?? null;

  const [clinicName, setClinicName] = useState('');
  const [patientCode, setPatientCode] = useState('');  // read-only (D-047)
  const [clientType, setClientType] = useState<ClientType>('clinic');
  // null = no clinic colour, the AV Suite theme applies.
  const [brandColor, setBrandColor] = useState<string | null>(null);
  const [colorDirty, setColorDirty] = useState(false);
  const [logoBase64, setLogoBase64] = useState<string | null>(null);
  const [logoMode, setLogoMode] = useState<LogoBgMode>('as_is');
  const [profile, setProfile] = useState<ProfileForm>(EMPTY_PROFILE);
  const [profileErrors, setProfileErrors] = useState<Partial<Record<keyof ClinicProfile, string>>>({});
  const [isAddUserOpen, setIsAddUserOpen] = useState(false);
  const [isPermissionsOpen, setIsPermissionsOpen] = useState(false);
  const [selectedUser, setSelectedUser] = useState<User | null>(null);
  const [toolsUser, setToolsUser] = useState<User | null>(null);
  const [resetUser, setResetUser] = useState<User | null>(null);
  const auditList = useListState(AUDIT_LIST);
  const auditPage = auditList.state.page;
  const auditOnlyMine = auditList.state.filters.mine === '1';
  const [selectedLogForDetails, setSelectedLogForDetails] = useState<AuditLog | null>(null);

  const { data: clinicSettings, isLoading: isLoadingSettings } = useClinicSettings(canViewClinic);
  const updateSettings = useUpdateClinicSettings();
  const deleteUser = useDeleteUser();
  const savedColor = clinicSettings?.branding_color ?? null;

  React.useEffect(() => {
    if (clinicSettings) {
      setClinicName(clinicSettings.name || '');
      setPatientCode(clinicSettings.code || '');
      setClientType(clinicSettings.client_type ?? 'clinic');
      setBrandColor(clinicSettings.branding_color ?? null);
      setColorDirty(false);
      setLogoBase64(clinicSettings.branding_logo_url ?? null);
      setLogoMode(clinicSettings.logo_bg_mode ?? 'as_is');
      const loaded = { ...EMPTY_PROFILE };
      for (const key of CLINIC_PROFILE_KEYS) loaded[key] = clinicSettings[key] ?? '';
      setProfile(loaded);
      setProfileErrors({});
    }
  }, [clinicSettings]);

  // Live preview of the colour while editing. Leaving the page without saving
  // restores the saved colour so an unsaved preview does not stick around.
  React.useEffect(() => {
    document.documentElement.style.setProperty('--brand-navy', brandColor || THEME_DEFAULT_COLOR);
  }, [brandColor]);
  const savedColorRef = React.useRef<string | null>(savedColor);
  savedColorRef.current = savedColor;
  React.useEffect(() => {
    // Unmount only: read the latest saved colour from the ref.
    return () => {
      document.documentElement.style.setProperty('--brand-navy', savedColorRef.current || THEME_DEFAULT_COLOR);
    };
  }, []);

  const { data: usersResponse, isLoading: isLoadingUsers } = useUsers(canViewUsers);
  const users = usersResponse || [];

  // Audit logs are clinic-scoped by the backend. Previously the page always
  // filtered to the signed-in user, so admins only saw their own actions.
  const { data: auditResponse, isLoading: isLoadingAudit } = useAuditLogs(
    auditPage,
    50,
    auditOnlyMine ? userId : null,
    canViewAudit,
    { sort: auditList.state.sort, order: auditList.state.order },
  );
  const auditLogs = auditResponse?.data || [];
  const auditTotal = auditResponse?.meta?.total ?? auditLogs.length;

  const userName = (id: string | null | undefined) => {
    if (!id) return 'System';
    const u = users.find((user) => user.id === id);
    return u ? `${u.first_name} ${u.last_name}` : `User #${id.slice(0, 8).toUpperCase()}`;
  };

  const handleSaveClinic = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canEditClinic) {
      toast.error('You do not have permission to edit clinic settings');
      return;
    }
    const problems = clinicProfileErrors(profile);
    setProfileErrors(problems);
    if (Object.keys(problems).length > 0) {
      toast.error('Check the clinic details');
      return;
    }
    // Empty fields are saved as empty (null), GSTIN in capitals.
    const profilePayload: Partial<ClinicProfile> = {};
    for (const key of CLINIC_PROFILE_KEYS) {
      const value = profile[key].trim();
      profilePayload[key] = value ? (key === 'gstin' ? value.toUpperCase() : value) : null;
    }
    try {
      await updateSettings.mutateAsync({
        name: clinicName,
        // D-047: the clinic code is set by AV only and is never sent from here.
        // Only sent when it was changed (the API treats a missing value as unchanged).
        ...(clientType !== (clinicSettings?.client_type ?? 'clinic') ? { client_type: clientType } : {}),
        ...profilePayload,
        // Only send the colour when it was changed, so saving the name never
        // writes a default colour over the theme (null resets to the theme).
        ...(colorDirty ? { branding_color: brandColor } : {}),
        // Unchanged logo is not sent again (it is checked and resized on upload).
        ...(logoBase64 !== (clinicSettings?.branding_logo_url ?? null) ? { branding_logo_url: logoBase64 } : {}),
        ...(logoMode !== (clinicSettings?.logo_bg_mode ?? 'as_is') ? { logo_bg_mode: logoMode } : {}),
      });
      toast.success('Clinic settings saved');
    } catch (err: any) {
      toast.error(err?.message || 'Failed to save clinic settings');
    }
  };

  const auditColumns: Column<AuditLog>[] = [
    {
      key: 'action',
      header: 'Action',
      sortKey: 'action',
      render: (log) => (
        <Badge tone={actionTone(log.action)} className="font-mono uppercase">
          {log.action}
        </Badge>
      ),
    },
    {
      key: 'entity_type',
      header: 'Entity',
      sortKey: 'entity',
      render: (log) => <span className="font-semibold capitalize text-ink">{log.entity_type.replace(/_/g, ' ')}</span>,
    },
    {
      key: 'entity_id',
      header: 'Entity Ref',
      render: (log) =>
        log.entity_id ? (
          <span title={log.entity_id} className="font-mono text-xs text-muted">
            #{log.entity_id.slice(0, 8).toUpperCase()}
          </span>
        ) : (
          <span className="text-slate-400">-</span>
        ),
    },
    { key: 'user_id', header: 'By', render: (log) => <span className="text-ink-2">{userName(log.user_id)}</span> },
    {
      key: 'details',
      header: 'Details',
      render: (log) => (
        <button
          onClick={() => setSelectedLogForDetails(log)}
          className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border border-line bg-card px-2.5 text-xs font-semibold text-ink-2 transition-colors hover:bg-canvas"
        >
          <FileText className="h-3.5 w-3.5" />
          View Payload
        </button>
      ),
    },
    {
      key: 'created_at',
      header: 'Time',
      sortKey: 'created',
      render: (log) => <span className="whitespace-nowrap text-xs tabular-nums text-muted">{formatTimestamp(log.created_at)}</span>,
    },
  ];

  const userColumns: Column<User>[] = [
    {
      key: 'name',
      header: 'User',
      render: (u) => (
        <div className="flex items-center gap-3">
          <Avatar name={`${u.first_name} ${u.last_name}`} size={32} />
          <div className="min-w-0">
            <p className="whitespace-nowrap font-semibold text-ink">
              {u.first_name} {u.last_name}
              {u.id === userId && <span className="ml-1.5 text-xs font-medium text-muted">(you)</span>}
            </p>
            <p className="text-xs text-muted">{u.email}</p>
          </div>
        </div>
      ),
    },
    {
      key: 'role',
      header: 'Role',
      render: (u) => (
        <Badge tone={ROLE_TONE[u.role] ?? 'neutral'} className="whitespace-nowrap capitalize">
          {u.role.replace(/_/g, ' ')}
        </Badge>
      ),
    },
    {
      key: 'tools',
      header: 'Tools',
      render: (u) => {
        if (!u.tools) return <span className="text-xs text-muted">-</span>;
        const on = TOOL_KEYS.filter((k) => u.tools?.[k]);
        return on.length ? (
          <div className="flex flex-wrap gap-1">
            {on.map((k) => (
              <Badge key={k} tone="active" className="whitespace-nowrap">
                {toolLabel(k)}
              </Badge>
            ))}
          </div>
        ) : (
          <span className="text-xs text-muted">None</span>
        );
      },
    },
    {
      key: 'is_active',
      header: 'Status',
      render: (u) => (u.is_active ? <Badge tone="ok">Active</Badge> : <Badge tone="neutral">Inactive</Badge>),
    },
    {
      key: 'actions',
      header: 'Actions',
      render: (u) => (
        <div className="flex items-center gap-2">
          {canEditPermissions && (
            <button
              onClick={() => setToolsUser(u)}
              className="inline-flex h-8 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-line bg-card px-2.5 text-xs font-semibold text-ink-2 transition-colors hover:bg-canvas"
            >
              <Wrench className="h-3.5 w-3.5" />
              Tool Access
            </button>
          )}
          {canEditPermissions && (
            <button
              onClick={() => {
                setSelectedUser(u);
                setIsPermissionsOpen(true);
              }}
              className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-lg bg-info-wash px-2.5 text-xs font-semibold text-info transition-colors hover:bg-[#dde2fa]"
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              <span className="whitespace-nowrap">Edit Permissions</span>
            </button>
          )}
          {isAdmin && u.id !== userId && u.is_active && (
            <button
              onClick={() => setResetUser(u)}
              className="inline-flex h-8 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-line bg-card px-2.5 text-xs font-semibold text-ink-2 transition-colors hover:bg-canvas"
            >
              <KeyRound className="h-3.5 w-3.5" />
              Reset password
            </button>
          )}
          {canDeleteUser && u.id !== userId && (
            <button
              onClick={async () => {
                if (window.confirm(`Are you sure you want to remove ${u.first_name} ${u.last_name}?`)) {
                  try {
                    await deleteUser.mutateAsync(u.id);
                    toast.success('User removed successfully');
                  } catch (err: any) {
                    toast.error(err.response?.data?.detail || 'Failed to remove user');
                  }
                }
              }}
              disabled={deleteUser.isPending}
              className="grid h-8 w-8 cursor-pointer place-items-center rounded-lg text-danger transition-colors hover:bg-danger-wash disabled:opacity-50"
              title="Remove User"
              aria-label={`Remove ${u.first_name} ${u.last_name}`}
            >
              <Trash2 className="h-4 w-4" />
            </button>
          )}
        </div>
      ),
    },
  ];

  // My account is open to everyone, so only an empty tab list restricts the page.
  if (visibleTabs.length === 0) {
    // AccessRestricted renders its own AppShell.
    return <AccessRestricted message="Clinic settings are restricted." />;
  }

  return (
    <AppShell>
      <div className="space-y-6">
        <PageHeader
          title="Clinic Settings"
          subtitle="Manage clinic branding, users and audit logs"
          actions={
            activeTab === 'users' && canCreateUser ? (
              <Button onClick={() => setIsAddUserOpen(true)}>
                <Plus className="h-4 w-4" />
                <span>Add User</span>
              </Button>
            ) : null
          }
        />

        <SegmentGroup>
          {visibleTabs.map((tab) => (
            <SegmentTab key={tab.key} active={activeTab === tab.key} onClick={() => setSelectedTab(tab.key)} icon={tab.icon}>
              {tab.label}
              {tab.key === 'audit' && (
                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-bold tabular-nums text-muted">
                  {auditTotal}
                </span>
              )}
            </SegmentTab>
          ))}
        </SegmentGroup>

        {/* Clinic Branding Settings Tab */}
        {activeTab === 'clinic' && (
          <form onSubmit={handleSaveClinic} className="grid max-w-5xl gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
            <Card className="space-y-5 p-6">
              <div className="flex items-start gap-2.5 rounded-xl border border-logo-teal/25 bg-logo-teal-wash px-3.5 py-3 text-xs leading-relaxed text-logo-teal-ink">
                <Info className="mt-0.5 h-4 w-4 shrink-0" />
                <span>
                  Your clinic name, colour and logo appear in this CRM&apos;s sidebar and header, and on your public
                  booking page.
                </span>
              </div>

              {isLoadingSettings ? (
                <div className="flex items-center gap-2 py-6 text-sm text-muted">
                  <Loader2 className="h-4 w-4 animate-spin text-grove" /> Loading clinic settings...
                </div>
              ) : (
                <>
                  <div>
                    <FieldLabel htmlFor="clinic-name">Clinic Name</FieldLabel>
                    <input
                      id="clinic-name"
                      type="text"
                      value={clinicName}
                      onChange={(e) => setClinicName(e.target.value)}
                      disabled={!canEditClinic}
                      className={inputClass}
                    />
                  </div>

                  <div>
                    <FieldLabel htmlFor="clinic-code">Patient ID code</FieldLabel>
                    <input
                      id="clinic-code"
                      type="text"
                      value={patientCode}
                      readOnly
                      aria-readonly="true"
                      autoComplete="off"
                      spellCheck={false}
                      aria-describedby="clinic-code-help"
                      className={`${inputClass} max-w-[10rem] cursor-default bg-canvas font-mono uppercase`}
                    />
                    <p id="clinic-code-help" className="mt-1.5 text-xs text-muted">
                      Starts every Patient ID, for example{' '}
                      <span className="font-mono font-semibold text-ink-2">
                        {formatPatientNumber(123, clinicName, CLINIC_CODE_PATTERN.test(patientCode.trim().toUpperCase()) ? patientCode.trim().toUpperCase() : clinicSettings?.code)}
                      </span>
                      . Set by AV Suite when your clinic was set up and it cannot be changed here. Contact AV support if it is wrong.
                    </p>
                  </div>

                  <div>
                    <FieldLabel htmlFor="client-type">Client type</FieldLabel>
                    <select
                      id="client-type"
                      value={clientType}
                      onChange={(e) => setClientType(e.target.value as ClientType)}
                      disabled={!canEditClinic}
                      className={`${inputClass} max-w-[14rem]`}
                    >
                      {CLIENT_TYPE_OPTIONS.map((option) => (
                        <option key={option.value} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                    <p className="mt-1.5 text-xs text-muted">Clinic, hospital or home care service.</p>
                  </div>

                  <div>
                    <FieldLabel htmlFor="brand-color">Brand Accent Colour</FieldLabel>
                    <div className="flex flex-wrap items-center gap-3">
                      <input
                        id="brand-color"
                        type="color"
                        value={brandColor || THEME_DEFAULT_COLOR}
                        onChange={(e) => {
                          setBrandColor(e.target.value);
                          setColorDirty(true);
                        }}
                        disabled={!canEditClinic}
                        className="h-10 w-12 cursor-pointer rounded-[10px] border border-line bg-card p-1 disabled:cursor-not-allowed disabled:opacity-60"
                      />
                      <span className="font-mono text-xs uppercase text-muted">
                        {brandColor ? brandColor : `${THEME_DEFAULT_COLOR} (AV Suite default)`}
                      </span>
                      {canEditClinic && brandColor && (
                        <button
                          type="button"
                          onClick={() => {
                            setBrandColor(null);
                            setColorDirty(true);
                          }}
                          className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-semibold text-grove hover:text-grove-hover"
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                          Use AV Suite default
                        </button>
                      )}
                    </div>
                  </div>

                  <LogoLetterheadField
                    logo={logoBase64}
                    mode={logoMode}
                    canEdit={canEditClinic}
                    savedLowContrast={!!clinicSettings?.logo_low_contrast}
                    isSaved={
                      logoBase64 === (clinicSettings?.branding_logo_url ?? null) &&
                      logoMode === (clinicSettings?.logo_bg_mode ?? 'as_is')
                    }
                    doctorName={profile.display_doctor_name}
                    phone={profile.phone}
                    email={profile.email}
                    onLogoChange={setLogoBase64}
                    onModeChange={setLogoMode}
                  />

                  <div className="space-y-4 border-t border-line pt-5">
                    <div>
                      <h3 className="font-display text-sm font-bold text-ink">Clinic details for invoices and reports</h3>
                      <p className="mt-0.5 text-xs text-muted">
                        Printed on invoices, receipts and clinical reports. Leave a field empty to keep it off.
                      </p>
                    </div>
                    <div className="grid gap-4 sm:grid-cols-2">
                      {PROFILE_FIELDS.map((field) => (
                        <div key={field.key} className={field.wide ? 'sm:col-span-2' : undefined}>
                          <FieldLabel htmlFor={`clinic-${field.key}`}>{field.label}</FieldLabel>
                          {field.wide ? (
                            <textarea
                              id={`clinic-${field.key}`}
                              rows={2}
                              value={profile[field.key]}
                              maxLength={field.max}
                              placeholder={field.placeholder}
                              onChange={(e) => setProfile((p) => ({ ...p, [field.key]: e.target.value }))}
                              disabled={!canEditClinic}
                              className={`${inputClass} h-auto py-2`}
                            />
                          ) : (
                            <input
                              id={`clinic-${field.key}`}
                              type={field.type ?? 'text'}
                              value={profile[field.key]}
                              maxLength={field.max}
                              placeholder={field.placeholder}
                              inputMode={field.key === 'pincode' ? 'numeric' : undefined}
                              onChange={(e) => {
                                setProfile((p) => ({ ...p, [field.key]: e.target.value }));
                                setProfileErrors((errs) => ({ ...errs, [field.key]: undefined }));
                              }}
                              disabled={!canEditClinic}
                              className={`${inputClass}${profileErrors[field.key] ? ' border-danger' : ''}`}
                            />
                          )}
                          {profileErrors[field.key] && (
                            <p className="mt-1.5 text-xs font-medium text-danger">{profileErrors[field.key]}</p>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>

                  {canEditClinic && (
                    <div className="border-t border-line pt-5">
                      <Button type="submit" disabled={updateSettings.isPending}>
                        {updateSettings.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                        <span>Save Settings</span>
                      </Button>
                    </div>
                  )}
                </>
              )}
            </Card>

            {/* Live preview of how the branding looks in the sidebar */}
            <div className="space-y-2">
              <p className="text-xs font-semibold uppercase tracking-[0.08em] text-muted">Sidebar preview</p>
              <div
                className="overflow-hidden rounded-2xl p-4 text-white shadow-card"
                style={{ background: brandColor || THEME_DEFAULT_COLOR }}
              >
                <div className="flex items-center gap-3">
                  <span className="grid h-10 w-10 shrink-0 place-items-center overflow-hidden rounded-[11px] bg-white p-1">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={logoBase64 || asset('/brand/av-logo-mark.png')} alt="" className="h-full w-full object-contain" />
                  </span>
                  <div className="min-w-0">
                    <p className="truncate font-display text-sm font-bold">{clinicName || 'Your clinic'}</p>
                    <p className="text-[11px] text-white/70">Clinic CRM</p>
                  </div>
                </div>
                <div className="mt-4 space-y-1">
                  <div className="flex items-center gap-2 rounded-lg bg-white/10 px-3 py-2 text-xs font-semibold">
                    <span className="h-1.5 w-1.5 rounded-full bg-lime" /> Dashboard
                  </div>
                  <div className="px-3 py-2 text-xs text-white/70">Patients</div>
                </div>
              </div>
            </div>
          </form>
        )}

        {activeTab === 'account' && <MyAccountPanel />}

        {activeTab === 'fees' && <FeeListPanel canEdit={isAdmin} />}

        {/* User Management Tab */}
        {activeTab === 'users' && <DataTable columns={userColumns} data={users} isLoading={isLoadingUsers} />}

        {/* Audit Log Tab */}
        {activeTab === 'audit' && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <SegmentGroup aria-label="Audit log scope">
                <SegmentTab
                  active={!auditOnlyMine}
                  onClick={() => auditList.update({ filters: { mine: '' } })}
                  icon={Users}
                >
                  All users
                </SegmentTab>
                <SegmentTab
                  active={auditOnlyMine}
                  onClick={() => auditList.update({ filters: { mine: '1' } })}
                  icon={ShieldCheck}
                >
                  Only my actions
                </SegmentTab>
              </SegmentGroup>
              <span className="text-xs font-medium text-muted">{auditTotal} entries</span>
            </div>
            <ListToolbar active={auditList.active} onClear={auditList.clear}>
              <SortControl
                options={AUDIT_SORT_OPTIONS}
                sort={auditList.state.sort}
                order={auditList.state.order}
                onChange={(sort, order) =>
                  auditList.update({ sort, order: sort === auditList.state.sort ? order : orderForSort(AUDIT_LIST, sort) })
                }
              />
            </ListToolbar>
            {/* No search box: the audit API pages on the server and has no search
                parameter, so a client-side box would only filter the current page. */}
            <DataTable
              columns={auditColumns}
              data={auditLogs}
              isLoading={isLoadingAudit}
              totalItems={auditTotal}
              currentPage={auditPage}
              pageSize={50}
              onPageChange={(page) => auditList.update({ page })}
              sort={{ key: auditList.state.sort, order: auditList.state.order }}
              onSortChange={(key) =>
                auditList.update(
                  key === auditList.state.sort
                    ? { order: auditList.state.order === 'asc' ? 'desc' : 'asc' }
                    : { sort: key, order: orderForSort(AUDIT_LIST, key) },
                )
              }
              emptyMessage="No audit entries yet."
            />
          </div>
        )}
      </div>

      <AddUserSlideOver isOpen={isAddUserOpen} onClose={() => setIsAddUserOpen(false)} />
      <ResetPasswordSlideOver user={resetUser} onClose={() => setResetUser(null)} />
      <UserToolsSlideOver isOpen={!!toolsUser} onClose={() => setToolsUser(null)} user={toolsUser} />
      <UserPermissionsSlideOver
        isOpen={isPermissionsOpen}
        onClose={() => setIsPermissionsOpen(false)}
        user={selectedUser}
      />
      <JsonViewerSlideOver
        isOpen={!!selectedLogForDetails}
        onClose={() => setSelectedLogForDetails(null)}
        title={`Log Details: ${selectedLogForDetails?.action || ''}`}
        data={selectedLogForDetails?.details || {}}
      />
    </AppShell>
  );
}
