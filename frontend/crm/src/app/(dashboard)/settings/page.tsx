'use client';

import React, { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { AppShell } from '../../../components/layout/AppShell';
import { DataTable, Column } from '../../../components/ui/DataTable';
import { AccessRestricted } from '../../../components/ui/AccessRestricted';
import { User } from '../../../types/api';
import { useUsers, useDeleteUser, useResetUserPassword } from '../../../features/users/api';
import { AuditLogPanel } from '../../../features/audit/components/AuditLogPanel';
import { useAuthStore } from '../../../store';
import { canAccessModule, hasCapability, usePermissionSubscription } from '../../../config/permissions';
import { Settings as SettingsIcon, IndianRupee, Users, FileText, Save, Plus, Loader2, Trash2, Info, RotateCcw, ShieldCheck, KeyRound, UserCircle, Smartphone } from 'lucide-react';
import { toast } from 'sonner';
import {
  type ClinicSettings,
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
import { type ClinicForm, afterSave, changedFields, formFrom } from '../../../features/settings/clinicForm';
import { type TabKey, emailParts, settingsHeading, tabFromAddress, useNarrowTable, writeTabToAddress } from '../../../features/settings/pageLayout';
import { LoadError } from '../../../features/settings/components/LoadError';
import { apiErrorCode } from '../../../lib/api-client';
import { CLINIC_CODE_PATTERN, formatPatientNumber } from '../../../lib/patientNumber';
import { ROLE_LABEL } from '../../../lib/workspaces';
import { FeeListPanel } from '../../../features/settings/components/FeeListPanel';
import { AddUserSlideOver } from '../../../features/users/components/AddUserSlideOver';
import { UserAccessSlideOver } from '../../../features/users/components/UserAccessSlideOver';
import { TOOL_KEYS, toolLabel } from '../../../features/users/tools';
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
import { ResetTwoStepSlideOver } from '../../../features/users/components/ResetTwoStepSlideOver';
import { PhoneInput } from '../../../components/ui/PhoneInput';
import { displayPhone } from '../../../lib/phone';

/** The AV Suite theme colour (globals.css --brand-navy). Used when a clinic has no colour of its own. */
const THEME_DEFAULT_COLOR = '#0b1238';

const ROLE_TONE: Record<string, BadgeTone> = {
  admin: 'info',
  therapist: 'active',
  front_desk: 'warn',
};

// useSearchParams (the open tab and the audit log's filters live in the URL) needs a Suspense boundary.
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
  const canEditUsers = hasCapability('users.edit');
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
  // ?tab=account opens My account directly (staff without Settings access reach it from the sidebar),
  // ?tab=audit the audit log with its filters.
  const tabInAddress = tabFromAddress(useSearchParams().get('tab'));
  const [selectedTab, setSelectedTab] = useState<TabKey | null>(tabInAddress);
  const [followed, setFollowed] = useState(tabInAddress);
  if (followed !== tabInAddress) {
    // The address changed on its own (a link, the Back button) or was just written by selectTab.
    setFollowed(tabInAddress);
    if (tabInAddress) setSelectedTab(tabInAddress);
    else if (selectedTab === 'audit') setSelectedTab(null);
  }
  const selectTab = (key: TabKey) => {
    setSelectedTab(key);
    writeTabToAddress(key);
  };
  const activeTab: TabKey | null =
    selectedTab && visibleTabs.some((t) => t.key === selectedTab) ? selectedTab : visibleTabs[0]?.key ?? null;

  const [clinicName, setClinicName] = useState('');
  const [patientCode, setPatientCode] = useState('');  // read-only (D-047)
  // null = no clinic colour, the AV Suite theme applies.
  const [brandColor, setBrandColor] = useState<string | null>(null);
  const [logoBase64, setLogoBase64] = useState<string | null>(null);
  const [logoMode, setLogoMode] = useState<LogoBgMode>('as_is');
  const [profile, setProfile] = useState<ProfileForm>(EMPTY_PROFILE);
  const [profileErrors, setProfileErrors] = useState<Partial<Record<keyof ClinicProfile, string>>>({});
  const [isAddUserOpen, setIsAddUserOpen] = useState(false);
  const [accessUser, setAccessUser] = useState<User | null>(null);
  const [resetUser, setResetUser] = useState<User | null>(null);
  const [resetTwoStepUser, setResetTwoStepUser] = useState<User | null>(null);
  const {
    data: clinicSettings,
    isLoading: isLoadingSettings,
    isFetching: isFetchingSettings,
    refetch: refetchSettings,
  } = useClinicSettings(canViewClinic);
  // The settings this form was opened with. A save compares and checks against these.
  const [opened, setOpened] = useState<ClinicSettings | null>(null);
  const [changedElsewhere, setChangedElsewhere] = useState(false);
  const [formVersion, setFormVersion] = useState(0);
  const saving = React.useRef(false);
  const updateSettings = useUpdateClinicSettings();
  const deleteUser = useDeleteUser();
  const savedColor = clinicSettings?.branding_color ?? null;

  const form: ClinicForm = { color: brandColor, logo: logoBase64, mode: logoMode, profile };
  // Read after an await, when the values of the render that started it are old.
  const latest = React.useRef({ form, opened });
  latest.current = { form, opened };

  const showSettings = (settings: ClinicSettings, next: ClinicForm = formFrom(settings)) => {
    setOpened(settings);
    setClinicName(settings.name || '');
    setPatientCode(settings.code || '');
    setBrandColor(next.color);
    setLogoBase64(next.logo);
    setLogoMode(next.mode);
    setProfile(next.profile);
    setProfileErrors({});
    setChangedElsewhere(false);
  };

  React.useEffect(() => {
    // Our own save puts its answer on the screen itself.
    if (!clinicSettings || saving.current) return;
    const now = latest.current;
    const typed =
      now.opened?.id === clinicSettings.id && Object.keys(changedFields(now.form, now.opened)).length > 0;
    if (typed) {
      // Newer settings arrived while someone is typing: keep the text and say so.
      if (clinicSettings.updated_at !== now.opened?.updated_at) setChangedElsewhere(true);
      return;
    }
    showSettings(clinicSettings);
    setFormVersion((v) => v + 1);
  }, [clinicSettings]);

  const reloadSettings = async () => {
    const result = await refetchSettings();
    if (result.isError || !result.data) {
      toast.error('Could not load the clinic settings. Please try again.');
      return;
    }
    showSettings(result.data);
    setFormVersion((v) => v + 1);
  };

  // Live preview of the colour while editing. Leaving the page without saving
  // restores the saved colour so an unsaved preview does not stick around.
  // Not before the settings are there: people without this tab keep the clinic's colour.
  const settingsShown = !!opened;
  React.useEffect(() => {
    if (settingsShown) document.documentElement.style.setProperty('--brand-navy', brandColor || THEME_DEFAULT_COLOR);
  }, [brandColor, settingsShown]);
  const savedColorRef = React.useRef<string | null>(savedColor);
  savedColorRef.current = savedColor;
  React.useEffect(() => {
    // Unmount only: read the latest saved colour from the ref.
    return () => {
      if (latest.current.opened) document.documentElement.style.setProperty('--brand-navy', savedColorRef.current || THEME_DEFAULT_COLOR);
    };
  }, []);

  const {
    data: usersResponse,
    isLoading: isLoadingUsers,
    isError: isUsersError,
    isFetching: isFetchingUsers,
    refetch: refetchUsers,
  } = useUsers(canViewUsers);
  const users = usersResponse || [];

  const handleSaveClinic = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canEditClinic) {
      toast.error('You do not have permission to edit clinic settings');
      return;
    }
    if (!opened || saving.current) return;
    const sent = form;
    const changes = changedFields(sent, opened);
    // An old value nobody touched is not sent, so it is not checked either.
    const problems = Object.fromEntries(
      Object.entries(clinicProfileErrors(profile)).filter(([key]) => key in changes),
    ) as typeof profileErrors;
    setProfileErrors(problems);
    if (Object.keys(problems).length > 0) {
      toast.error('Check the clinic details');
      return;
    }
    if (Object.keys(changes).length === 0) {
      toast.info('Nothing has changed, so there is nothing to save.');
      return;
    }
    saving.current = true;
    try {
      // Only what was changed here. The clinic name and code are set by AV only
      // (L1, D-047) and are never sent.
      const saved = await updateSettings.mutateAsync({
        ...changes,
        ...(opened.updated_at ? { expected_updated_at: opened.updated_at } : {}),
      });
      showSettings(saved, afterSave(latest.current.form, sent, saved));
      toast.success('Clinic settings saved');
    } catch (err: any) {
      if (apiErrorCode(err) === 'CHANGED_ELSEWHERE') setChangedElsewhere(true);
      toast.error(err?.message || 'Failed to save clinic settings');
    } finally {
      saving.current = false;
    }
  };

  const userColumns: Column<User>[] = [
    {
      key: 'name',
      header: 'User',
      render: (u) => (
        <div className="flex items-center gap-3">
          <Avatar name={`${u.first_name} ${u.last_name}`} size={32} />
          <div className="min-w-0">
            <p className="flex min-w-32 flex-wrap items-center gap-x-1.5 gap-y-0.5 font-semibold text-ink">
              <span className="[overflow-wrap:anywhere]">
                {u.first_name} {u.last_name}
              </span>
              {u.id === userId && <span className="text-xs font-medium text-muted">(you)</span>}
              {u.is_owner && (
                <Badge tone="neutral" className="whitespace-nowrap">
                  Owner
                </Badge>
              )}
            </p>
            <p className="text-xs text-muted [overflow-wrap:anywhere]">
              {/* A long email breaks after "@" or "." first, inside a word only when it must. */}
              {emailParts(u.email).map((part, i) => (
                <React.Fragment key={i}>
                  {i > 0 && <wbr />}
                  {part}
                </React.Fragment>
              ))}
            </p>
          </div>
        </div>
      ),
    },
    {
      key: 'role',
      header: 'Role',
      render: (u) => (
        <Badge tone={ROLE_TONE[u.role] ?? 'neutral'} className="whitespace-nowrap capitalize">
          {ROLE_LABEL[u.role] ?? u.role}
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
      render: (u) => {
        // Only the clinic owner changes the owner's account (the backend refuses it too).
        const ownerRow = !!u.is_owner && u.id !== userId;
        return (
        <div className="flex flex-wrap items-center gap-2 xl:min-w-60">
          {canEditPermissions && (
            <button
              onClick={() => setAccessUser(u)}
              className="inline-flex h-8 max-md:h-10 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg bg-info-wash px-2.5 text-xs font-semibold text-info transition-colors hover:bg-[#dde2fa]"
            >
              <ShieldCheck className="h-3.5 w-3.5" />
              Access
            </button>
          )}
          {(isAdmin || (canEditUsers && canEditPermissions && u.role !== 'admin')) && !ownerRow && u.id !== userId && u.is_active && (
            <button
              onClick={() => setResetUser(u)}
              className="inline-flex h-8 max-md:h-10 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-line bg-card px-2.5 text-xs font-semibold text-ink-2 transition-colors hover:bg-canvas"
            >
              <KeyRound className="h-3.5 w-3.5" />
              Reset password
            </button>
          )}
          {(isAdmin || (canEditUsers && canEditPermissions && u.role !== 'admin')) && !ownerRow && u.id !== userId && u.is_active && (
            <button
              onClick={() => setResetTwoStepUser(u)}
              className="inline-flex h-8 max-md:h-10 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-line bg-card px-2.5 text-xs font-semibold text-ink-2 transition-colors hover:bg-canvas"
            >
              <Smartphone className="h-3.5 w-3.5" />
              Reset two-step login
            </button>
          )}
          {canDeleteUser && !ownerRow && u.id !== userId && (
            <button
              onClick={async () => {
                if (window.confirm(`Are you sure you want to remove ${u.first_name} ${u.last_name}?`)) {
                  try {
                    await deleteUser.mutateAsync(u.id);
                    toast.success('User removed successfully');
                  } catch (err: any) {
                    // The api client has put the server's sentence here, whatever shape the answer had.
                    toast.error(err?.message || 'Could not remove this user');
                  }
                }
              }}
              disabled={deleteUser.isPending}
              className="grid h-8 w-8 max-md:h-10 max-md:w-10 cursor-pointer place-items-center rounded-lg text-danger transition-colors hover:bg-danger-wash disabled:opacity-50"
              title="Remove User"
              aria-label={`Remove ${u.first_name} ${u.last_name}`}
            >
              <Trash2 className="h-4 w-4" />
            </button>
          )}
        </div>
        );
      },
    },
  ];

  // Role, status and tools go below the name when five columns would push the actions off the screen.
  const narrowTable = useNarrowTable();
  const byKey = (key: string) => userColumns.find((c) => c.key === key)!;
  const shownUserColumns: Column<User>[] = narrowTable
    ? [
        {
          ...byKey('name'),
          render: (u) => (
            <div className="space-y-2">
              {byKey('name').render!(u)}
              <div className="flex flex-wrap gap-1">
                {byKey('role').render!(u)}
                {byKey('is_active').render!(u)}
              </div>
              {TOOL_KEYS.some((k) => u.tools?.[k]) ? byKey('tools').render!(u) : <p className="text-xs text-muted">No tools</p>}
            </div>
          ),
        },
        byKey('actions'),
      ]
    : userColumns;

  // My account is open to everyone, so only an empty tab list restricts the page.
  if (visibleTabs.length === 0) {
    // AccessRestricted renders its own AppShell.
    return <AccessRestricted />;
  }

  return (
    <AppShell>
      <div className="space-y-6">
        <PageHeader
          {...settingsHeading(visibleTabs.map((t) => t.key))}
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
            <SegmentTab key={tab.key} active={activeTab === tab.key} onClick={() => selectTab(tab.key)} icon={tab.icon}>
              {tab.label}
            </SegmentTab>
          ))}
        </SegmentGroup>

        {/* Clinic Branding Settings Tab */}
        {activeTab === 'clinic' && !clinicSettings && !isLoadingSettings && (
          <LoadError what="the clinic settings" onRetry={() => void refetchSettings()} busy={isFetchingSettings} />
        )}
        {activeTab === 'clinic' && (clinicSettings || isLoadingSettings) && (
          <form onSubmit={handleSaveClinic} className="grid max-w-5xl grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
            <Card className="space-y-5 p-6">
              <div className="flex items-start gap-2.5 rounded-xl border border-logo-teal/25 bg-logo-teal-wash px-3.5 py-3 text-xs leading-relaxed text-logo-teal-ink">
                <Info className="mt-0.5 h-4 w-4 shrink-0" />
                <span>
                  Your clinic logo is at the top of every CRM page; without a logo the clinic name is there. The
                  clinic name is also at the bottom of the sidebar. Both appear on your public booking page and on
                  invoices and reports. The colour is used in the CRM sidebar.
                </span>
              </div>

              {isLoadingSettings || !opened ? (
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
                      readOnly
                      aria-readonly="true"
                      aria-describedby="clinic-name-help"
                      className={`${inputClass} cursor-default bg-canvas`}
                    />
                    <p id="clinic-name-help" className="mt-1.5 text-xs text-muted">
                      Contact AV support to change.
                    </p>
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
                    <FieldLabel htmlFor="brand-color">Brand Accent Colour</FieldLabel>
                    <div className="flex flex-wrap items-center gap-3">
                      <input
                        id="brand-color"
                        type="color"
                        value={brandColor || THEME_DEFAULT_COLOR}
                        onChange={(e) => {
                          setBrandColor(e.target.value);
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
                    key={formVersion}
                    logo={logoBase64}
                    mode={logoMode}
                    canEdit={canEditClinic}
                    savedLowContrast={!!opened?.logo_low_contrast}
                    isSaved={
                      logoBase64 === (opened?.branding_logo_url ?? null) &&
                      logoMode === (opened?.logo_bg_mode ?? 'as_is')
                    }
                    doctorName={profile.display_doctor_name}
                    phone={displayPhone(profile.phone)}
                    email={profile.email}
                    onLogoChange={setLogoBase64}
                    onModeChange={setLogoMode}
                  />

                  <div className="@container space-y-4 border-t border-line pt-5">
                    <div>
                      <h3 className="font-display text-sm font-bold text-ink">Clinic details for invoices and reports</h3>
                      <p className="mt-0.5 text-xs text-muted">
                        Printed on invoices, receipts and clinical reports. Leave a field empty to keep it off.
                      </p>
                    </div>
                    {/* Two columns only where half the width holds a whole phone number: next to the
                        sidebar and the preview this form is narrow on a wide screen too. */}
                    <div className="grid grid-cols-1 gap-4 @lg:grid-cols-2">
                      {PROFILE_FIELDS.map((field) => (
                        <div key={field.key} className={field.wide ? '@lg:col-span-2' : undefined}>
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
                          ) : field.key === 'phone' ? (
                            <PhoneInput
                              id={`clinic-${field.key}`}
                              value={profile.phone}
                              disabled={!canEditClinic}
                              errorMessage={profileErrors.phone}
                              onChange={(v) => {
                                setProfile((p) => ({ ...p, phone: v }));
                                setProfileErrors((errs) => ({ ...errs, phone: undefined }));
                              }}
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
                          {field.key !== 'phone' && profileErrors[field.key] && (
                            <p className="mt-1.5 text-xs font-medium text-danger">{profileErrors[field.key]}</p>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>

                  {changedElsewhere && (
                    <div role="alert" className="space-y-3 rounded-xl border border-line bg-canvas p-3.5 text-sm text-ink">
                      <p>
                        <span className="font-semibold">Not saved.</span> Someone else changed this in the meantime. Reload to
                        see the new version. What you typed here is then replaced.
                      </p>
                      <Button type="button" variant="secondary" onClick={() => void reloadSettings()} disabled={isFetchingSettings}>
                        <RotateCcw className="h-4 w-4" />
                        <span>Reload</span>
                      </Button>
                    </div>
                  )}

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

            {/* Live preview of the sidebar: AV Suite at the top, the clinic's name at the bottom (D-030). */}
            <div className="space-y-2">
              <p className="text-xs font-semibold uppercase tracking-[0.08em] text-muted">Sidebar preview</p>
              <div
                className="overflow-hidden rounded-2xl p-4 text-white shadow-card"
                style={{ background: brandColor || THEME_DEFAULT_COLOR }}
              >
                <div className="flex items-center gap-3">
                  <span className="grid h-10 w-10 shrink-0 place-items-center overflow-hidden rounded-[11px] bg-white p-1">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={asset('/brand/av-logo-mark.png')} alt="" className="h-full w-full object-contain" />
                  </span>
                  <div className="min-w-0">
                    <p className="truncate font-display text-sm font-bold">AV Suite</p>
                    <p className="text-[11px] text-white/70">Clinic CRM</p>
                  </div>
                </div>
                <div className="mt-4 space-y-1">
                  <div className="flex items-center gap-2 rounded-lg bg-white/10 px-3 py-2 text-xs font-semibold">
                    <span className="h-1.5 w-1.5 rounded-full bg-lime" /> Dashboard
                  </div>
                  <div className="px-3 py-2 text-xs text-white/70">Patients</div>
                </div>
                <p className="mt-4 border-t border-white/10 pt-3 text-xs font-semibold [overflow-wrap:anywhere]">
                  {clinicName || 'Your clinic'}
                </p>
              </div>
            </div>
          </form>
        )}

        {activeTab === 'account' && <MyAccountPanel />}

        {activeTab === 'fees' && <FeeListPanel canEdit={isAdmin} />}

        {/* User Management Tab */}
        {activeTab === 'users' &&
          (isUsersError && !usersResponse ? (
            <LoadError what="the users" onRetry={() => void refetchUsers()} busy={isFetchingUsers} />
          ) : (
            <DataTable columns={shownUserColumns} data={users} isLoading={isLoadingUsers} />
          ))}

        {/* Audit Log Tab */}
        {activeTab === 'audit' && <AuditLogPanel userId={userId} />}
      </div>

      <AddUserSlideOver isOpen={isAddUserOpen} onClose={() => setIsAddUserOpen(false)} />
      <ResetPasswordSlideOver user={resetUser} onClose={() => setResetUser(null)} />
      <ResetTwoStepSlideOver user={resetTwoStepUser} onClose={() => setResetTwoStepUser(null)} />
      {accessUser && <UserAccessSlideOver user={accessUser} onClose={() => setAccessUser(null)} />}
    </AppShell>
  );
}
