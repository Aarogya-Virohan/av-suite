'use client';

import React, { useState } from 'react';
import { useParams, useRouter } from 'next/navigation';
import { AppShell } from '../../../../components/layout/AppShell';
import { usePatient, useDeletePatient, usePatientCaseId } from '../../../../features/patients/api';
import { useAuthStore } from '../../../../store';
import { getPermissionsForRole, canAccessModule, usePermissionSubscription } from '../../../../config/permissions';
import { AccessRestricted } from '../../../../components/ui/AccessRestricted';
import { TreatmentsTab } from '../../../../features/patients/components/TreatmentsTab';
import { SoapNotesTab } from '../../../../features/patients/components/SoapNotesTab';
import { DocumentsTab } from '../../../../features/patients/components/DocumentsTab';
import { ProgressionTab } from '../../../../features/patients/components/ProgressionTab';
import { PatientBillingTab } from '../../../../features/patients/components/PatientBillingTab';
import { EditPatientSlideOver } from '../../../../features/patients/components/EditPatientSlideOver';
import { WhatsAppButton } from '../../../../components/ui/WhatsAppButton';
import { ArrowLeft, FileText, CreditCard, Clock, Stethoscope, Activity, Camera, Dumbbell, ClipboardList, Edit2, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { Avatar, Button, Card } from '../../../../components/ui/brand';
import { cn } from '../../../../lib/cn';
import { PriorityContactStrip } from '../../../../features/screening/PriorityContacts';
import { TOOLS, TOOL_STATE_TEXT, toolLink, useEnabledProducts, visibleToolState, type ToolDef } from '../../../../features/hub/tools';
import { displayPhone } from '../../../../lib/phone';
import { formatPersonName } from '../../../../lib/person-name';
import { staffLanguageName, useStaffLanguageNames } from '../../../../lib/i18n';
import { currentAge } from '../../../../features/patients/ageDob';
import { LoadError } from '../../../../features/treatments/LoadError';
import { birthDateText } from '../../../../features/treatments/when';
import { Timeline } from './Timeline';

const TOOL_ICONS = {
  posture: Camera,
  exercises: Dumbbell,
  screening: ClipboardList,
} as const;

type TabKey = 'timeline' | 'documents' | 'treatments' | 'soapNotes' | 'progression' | 'billing';

export default function PatientWorkspacePage() {
  usePermissionSubscription(); // see Decisions.md D-013
  const params = useParams();
  const router = useRouter();
  const patientId = params?.id as string;
  const role = useAuthStore((s) => s.role);
  const capabilities = useAuthStore((s) => s.capabilities);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const { data: enabledProducts } = useEnabledProducts(isAuthenticated);
  // D5/D6: a tool the clinic's plan does not include is not shown; a tool the user
  // has no access to is shown disabled with "Ask your admin for access". Nothing is
  // shown until the clinic's products are known.
  const toolButtons = TOOLS.map((tool) => ({
    tool,
    state: enabledProducts ? visibleToolState(tool, enabledProducts, capabilities ?? {}) : null,
  })).filter((t): t is { tool: ToolDef; state: NonNullable<ReturnType<typeof visibleToolState>> } => t.state !== null);

  // Nothing is fetched for roles that cannot open the workspace (L-29).
  const canOpenWorkspace = canAccessModule('patients');
  const permissions = getPermissionsForRole(role).patientTabs;
  const { data: patient, isLoading, isFetching, error, refetch } = usePatient(patientId, canOpenWorkspace);
  const caseId = usePatientCaseId();
  const [activeTab, setActiveTab] = useState<TabKey>('timeline');
  const [openNoteId, setOpenNoteId] = useState<string | null>(null);
  const [isEditOpen, setIsEditOpen] = useState(false);
  const deletePatient = useDeletePatient();
  useStaffLanguageNames();

  if (!canOpenWorkspace) {
    // AccessRestricted renders its own AppShell (wrapping it again drew two sidebars).
    return <AccessRestricted />;
  }

  if (isLoading) {
    return (
      <AppShell>
        <Card className="p-10 text-center text-sm text-muted">Loading patient...</Card>
      </AppShell>
    );
  }

  if (!patient) {
    // Only an answer about this patient means "not found"; anything else is a failed load.
    const status = (error as { response?: { status?: number } } | null)?.response?.status;
    if (error && ![403, 404, 422].includes(status ?? 0)) {
      return (
        <AppShell>
          <LoadError what="this patient" onRetry={() => void refetch()} busy={isFetching} />
        </AppShell>
      );
    }
    return (
      <AppShell>
        <Card className="space-y-4 p-10 text-center">
          <p className="font-medium text-muted">Patient not found</p>
          <Button onClick={() => router.push('/patients')}>Return to Patients Directory</Button>
        </Card>
      </AppShell>
    );
  }

  const handleDelete = async () => {
    if (window.confirm(`Are you sure you want to delete ${formatPersonName(null, patient.first_name, patient.last_name)}?`)) {
      try {
        await deletePatient.mutateAsync(patient.id);
        toast.success('Patient deleted successfully');
        router.push('/patients');
      } catch (err) {
        toast.error('Failed to delete patient');
      }
    }
  };

  const allTabs: { key: TabKey; label: string; icon: React.ElementType }[] = [
    { key: 'timeline', label: 'Timeline', icon: Clock },
    { key: 'documents', label: 'Documents', icon: FileText },
    { key: 'treatments', label: 'Treatments', icon: Stethoscope },
    { key: 'soapNotes', label: 'SOAP & Assessments', icon: FileText },
    { key: 'progression', label: 'Progression', icon: Activity },
    { key: 'billing', label: 'Billing', icon: CreditCard },
  ];

  const visibleTabs = allTabs.filter((t) => {
    if (t.key === 'progression') return permissions.treatments;
    return permissions[t.key as keyof typeof permissions];
  });

  const openTab = (tab: TabKey, noteId: string | null = null) => {
    setOpenNoteId(noteId);
    setActiveTab(tab);
  };
  const age = currentAge(patient.age, patient.date_of_birth);
  const exercises = toolButtons.find((t) => t.tool.key === 'exercises');

  const ACTION_CLASS =
    'inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-[10px] border border-line bg-card px-3 text-xs font-semibold text-ink-2 transition-colors hover:border-slate-300 hover:bg-white disabled:cursor-not-allowed disabled:opacity-50';

  const tabBar = (
    // Every tab stays visible: three in a row on a phone, wrapped on a tablet (CRM-12).
    <div className="-mx-1 grid grid-cols-3 gap-1 px-1 pt-1 md:flex md:flex-wrap md:items-center">
      {visibleTabs.map((tab) => {
        const Icon = tab.icon;
        const isActive = activeTab === tab.key;
        return (
          <button
            key={tab.key}
            onClick={() => openTab(tab.key)}
            className={cn(
              'flex cursor-pointer items-center gap-2 rounded-[9px] px-3.5 py-2 text-[13px] font-semibold transition-colors max-md:min-h-10 max-md:justify-center max-md:px-1 max-md:py-1 max-md:text-xs max-md:leading-tight md:whitespace-nowrap',
              isActive ? 'bg-grove-wash text-grove' : 'text-muted hover:bg-slate-100 hover:text-ink',
            )}
          >
            <Icon className="h-4 w-4 shrink-0 max-md:hidden" />
            <span>{tab.label}</span>
          </button>
        );
      })}
    </div>
  );

  return (
    <AppShell>
      <div className="space-y-5">
        {/* Back Link */}
        <button
          onClick={() => router.push('/patients')}
          className="flex cursor-pointer items-center gap-1.5 text-xs font-medium text-muted transition-colors hover:text-grove"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          <span>Back to Patients Directory</span>
        </button>

        <PriorityContactStrip patientId={patient.id} />

        {/* Sticky Patient Workspace Header */}
        {/* #30: from md up the whole header stays on top; on a phone only the tab bar does. */}
        <Card className="space-y-4 p-6 md:sticky md:top-0 md:z-10">
          <div className="flex flex-col items-start justify-between gap-4 lg:flex-row lg:items-start">
            <div className="flex w-full min-w-0 items-center gap-4 max-sm:items-start">
              <Avatar
                name={formatPersonName(null, patient.first_name, patient.last_name)}
                size={60}
                className="ring-4 ring-logo-teal-wash"
              />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
                  <h1 className="min-w-0 [overflow-wrap:anywhere] font-display text-2xl font-bold tracking-tight text-ink">
                    {formatPersonName(null, patient.first_name, patient.last_name)}
                  </h1>
                  <WhatsAppButton phone={patient.phone} name={formatPersonName(null, patient.first_name, patient.last_name)} patientId={caseId(patient.display_number)} />
                </div>
                <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
                  <span>
                    Patient ID: <strong className="font-mono font-semibold text-ink-2">{caseId(patient.display_number)}</strong>
                  </span>
                  <span aria-hidden="true" className="max-sm:hidden">·</span>
                  <span>
                    Phone: <strong className="whitespace-nowrap font-semibold text-ink-2">{displayPhone(patient.phone)}</strong>
                  </span>
                  {age !== null && (
                    <>
                      <span aria-hidden="true" className="max-sm:hidden">·</span>
                      <span>
                        Age: <strong className="font-semibold text-ink-2">{age}</strong>
                      </span>
                    </>
                  )}
                  <span aria-hidden="true" className="max-sm:hidden">·</span>
                  <span>
                    Gender: <strong className="font-semibold capitalize text-ink-2">{patient.gender || 'Not set'}</strong>
                  </span>
                  <span aria-hidden="true" className="max-sm:hidden">·</span>
                  <span>
                    Preferred language:{' '}
                    <strong className="font-semibold text-ink-2">
                      {staffLanguageName(patient.preferred_language) || patient.preferred_language || 'Not set'}
                    </strong>
                  </span>
                  {patient.date_of_birth && (
                    <>
                      <span aria-hidden="true" className="max-sm:hidden">·</span>
                      <span>
                        DOB: <strong className="font-semibold text-ink-2">{birthDateText(patient.date_of_birth)}</strong>
                      </span>
                    </>
                  )}
                </div>
              </div>
            </div>

            {/* Record actions */}
            {(getPermissionsForRole(role).actions.editPatient || getPermissionsForRole(role).actions.deletePatient) && (
              <div className="flex shrink-0 items-center gap-2">
                {getPermissionsForRole(role).actions.editPatient && (
                  <button onClick={() => setIsEditOpen(true)} className={ACTION_CLASS}>
                    <Edit2 className="h-3.5 w-3.5" />
                    <span>Edit</span>
                  </button>
                )}

                {getPermissionsForRole(role).actions.deletePatient && (
                  <button
                    onClick={handleDelete}
                    disabled={deletePatient.isPending}
                    className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-[10px] bg-danger-wash px-3 text-xs font-semibold text-danger transition-colors hover:bg-[#f7d6d1] disabled:opacity-50"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                    <span>Delete</span>
                  </button>
                )}
              </div>
            )}
          </div>

          {/* Clinical tools: same window, labels from features/hub/tools.ts */}
          {toolButtons.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              {toolButtons.map(({ tool, state }) => {
                const Icon = TOOL_ICONS[tool.key];
                if (state.kind !== 'open') {
                  return (
                    <button key={tool.key} type="button" disabled title={TOOL_STATE_TEXT['no-access']} className={ACTION_CLASS}>
                      <Icon className="h-3.5 w-3.5" />
                      <span>{tool.label}</span>
                    </button>
                  );
                }
                return (
                  <a key={tool.key} href={toolLink(tool.key, patient.id)} className={ACTION_CLASS}>
                    <Icon className="h-3.5 w-3.5" />
                    <span>{tool.label}</span>
                  </a>
                );
              })}
              {toolButtons.some(({ state }) => state.kind !== 'open') && (
                <p className="w-full text-xs text-muted">You do not have access to the grey tools. Ask your admin if you need them.</p>
              )}
            </div>
          )}

          {/* Chief Complaint Banner */}
          <div className="rounded-xl border border-line bg-canvas px-4 py-3 text-[13px]">
            <span className="text-[11px] font-bold uppercase tracking-wider text-logo-teal-ink">Chief Complaint: </span>
            <span className="text-ink-2">{patient.chief_complaint}</span>
          </div>

          <div className="hidden md:block">{tabBar}</div>
        </Card>

        {/* Phone: the tab bar is its own sticky strip. */}
        <div className="sticky top-0 z-10 -mx-1 rounded-xl border border-line bg-card px-1 pb-1 md:hidden">{tabBar}</div>

        {/* Tab Content Body */}
        <div>
          {activeTab === 'timeline' && (
            <Timeline
              patientId={patient.id}
              createdAt={patient.created_at}
              products={enabledProducts}
              exercisesHref={exercises?.state.kind === 'open' ? toolLink('exercises', patient.id) : null}
              onOpen={openTab}
            />
          )}

          {activeTab === 'documents' && <DocumentsTab patientId={patient.id} />}

          {activeTab === 'treatments' && <TreatmentsTab patientId={patient.id} />}

          {activeTab === 'soapNotes' && <SoapNotesTab patientId={patient.id} openNoteId={openNoteId} />}

          {activeTab === 'progression' && <ProgressionTab patientId={patient.id} patientName={formatPersonName(null, patient.first_name, patient.last_name)} />}

          {activeTab === 'billing' && <PatientBillingTab patientId={patient.id} />}
        </div>
      </div>
      <EditPatientSlideOver isOpen={isEditOpen} onClose={() => setIsEditOpen(false)} patient={patient} />
    </AppShell>
  );
}
