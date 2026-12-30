"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { Patient, PatientGender } from "@/types/exercise";
import { createPatient, searchPatients } from "@/lib/api";
import { displayPhone } from "@/lib/house-format";
import { patientName } from "@/lib/patient-search";
import { patientsWithPhone } from "@/lib/phone-hint";
import { cn } from "@/lib/utils";
import {
  AGE_OR_DOB_HELP,
  MAX_PATIENT_AGE,
  ageDobBody,
  ageDobErrors,
  hasAgeDobError,
  clinicToday,
  ageFieldFor,
} from "@/lib/age-dob";

// Name and phone: same rules as before the redesign.
const NAME_PATTERN = /^[A-Za-z][A-Za-z .'-]{0,99}$/;
const PHONE_PATTERN = /^[0-9]{10}$/;

const input =
  "h-10 w-full rounded-[10px] border border-line bg-card px-3 text-sm text-ink placeholder:text-[#8a8fa6] transition-colors focus:border-grove focus:outline-none focus:ring-2 focus:ring-grove/15";
const label = "mb-1 block text-[11px] font-bold uppercase tracking-wide text-muted-foreground";

const fieldError = "mt-1 block text-xs font-medium text-danger";

/** So many known patients are listed; the rest are counted. */
const KNOWN_SHOWN = 5;

/** The number is already saved for these patients. Families share a phone, so it never blocks. */
export function KnownPhoneHint({
  phone,
  patients,
  caseId,
  onUse,
}: {
  phone: string;
  patients: Patient[];
  caseId: (displayNumber: number | null | undefined) => string;
  onUse: (patient: Patient) => void;
}) {
  return (
    <div className="rounded-[10px] bg-info-wash p-3 text-sm text-ink">
      <p>{displayPhone(phone)} is already saved for:</p>
      <ul className="mt-1.5 space-y-1.5">
        {patients.slice(0, KNOWN_SHOWN).map((p) => (
          <li key={p.id} className="flex items-center gap-2">
            <span className="min-w-0 flex-1 break-words">
              <span className="font-semibold">{patientName(p)}</span>
              <span className="block text-xs text-ink-2">{caseId(p.display_number)}</span>
            </span>
            <button
              type="button"
              onClick={() => onUse(p)}
              aria-label={`Choose ${patientName(p)}`}
              className="h-10 shrink-0 cursor-pointer rounded-lg border border-line bg-card px-3 text-sm font-semibold text-ink hover:border-grove hover:text-grove"
            >
              Choose
            </button>
          </li>
        ))}
      </ul>
      {patients.length > KNOWN_SHOWN && <p className="mt-1.5 text-xs">and {patients.length - KNOWN_SHOWN} more</p>}
      <p className="mt-1.5 text-xs text-ink-2">A family can share one number. You can still add the new patient.</p>
    </div>
  );
}

interface AddPatientFormProps {
  onCancel: () => void;
  onCreated: (patient: Patient) => void;
  /** The patient is already there: choose that one instead of adding a new one. */
  onUseExisting: (patient: Patient) => void;
  /** patients.view: without it nothing is looked up. */
  canView: boolean;
  caseId: (displayNumber: number | null | undefined) => string;
}

export function AddPatientForm({ onCancel, onCreated, onUseExisting, canView, caseId }: AddPatientFormProps) {
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [phone, setPhone] = useState("");
  const [age, setAge] = useState("");
  const [dateOfBirth, setDateOfBirth] = useState("");
  // A bad value is pointed out once the field is left; "one of the two is
  // missing" only after an attempt to add the patient.
  const [touched, setTouched] = useState({ age: false, dob: false });
  const [tried, setTried] = useState(false);
  const [gender, setGender] = useState<PatientGender | "">("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  // Who already has the typed number (LIVE-B6), for that number only.
  const [known, setKnown] = useState<{ phone: string; patients: Patient[] } | null>(null);
  const lookup = useRef<{ phone: string; found: Promise<Patient[]> } | null>(null);
  const knownPatients = known && known.phone === phone ? known.patients : [];

  /** One request per typed number, shared by the field and the Add button. */
  const lookUp = useCallback((number: string) => {
    if (lookup.current?.phone !== number) {
      const found = patientsWithPhone(searchPatients, number);
      lookup.current = { phone: number, found };
      void found.then((patients) => {
        if (lookup.current?.phone === number) setKnown({ phone: number, patients });
      });
    }
    return lookup.current!.found;
  }, []);

  const phoneComplete = canView && PHONE_PATTERN.test(phone);
  useEffect(() => {
    if (phoneComplete) void lookUp(phone);
  }, [phoneComplete, phone, lookUp]);

  const checks = ageDobErrors(age, dateOfBirth);
  const ageError = tried || touched.age ? checks.age : undefined;
  const dobError = tried || touched.dob ? checks.dob : undefined;
  const missing = tried ? checks.missing : undefined;
  // Both filled and not matching: said as soon as the date of birth is left, and again on Add.
  const mismatch = tried || touched.dob ? checks.mismatch : undefined;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setTried(true);
    const first = firstName.trim();
    const last = lastName.trim();
    if (!first || !last) return setError("First and last name are required.");
    if (!NAME_PATTERN.test(first) || !NAME_PATTERN.test(last)) {
      return setError("Names may only contain letters, spaces, hyphens, apostrophes and periods.");
    }
    if (phone && !PHONE_PATTERN.test(phone)) return setError("Phone number must be exactly 10 digits.");
    setError(null);
    if (hasAgeDobError(checks)) return;
    setSaving(true);
    // Added before the answer came: wait for it, and show the hint once.
    if (phoneComplete && known?.phone !== phone && (await lookUp(phone)).length > 0) return setSaving(false);
    try {
      const created = await createPatient({
        first_name: first,
        last_name: last,
        phone: phone || undefined,
        ...ageDobBody(age, dateOfBirth),
        gender: gender || undefined,
      });
      onCreated(created);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add the patient.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={submit} noValidate className="space-y-3 rounded-xl border border-line bg-card p-3.5">
      <p className="text-sm font-semibold text-ink">New patient</p>
      <div className="grid grid-cols-2 gap-2">
        <label className="block">
          <span className={label}>First name</span>
          <input
            className={input}
            autoFocus
            autoComplete="off"
            value={firstName}
            onChange={(e) => setFirstName(e.target.value.replace(/[^A-Za-z .'-]/g, ""))}
          />
        </label>
        <label className="block">
          <span className={label}>Last name</span>
          <input
            className={input}
            autoComplete="off"
            value={lastName}
            onChange={(e) => setLastName(e.target.value.replace(/[^A-Za-z .'-]/g, ""))}
          />
        </label>
      </div>
      <div className="grid grid-cols-2 gap-2">
        <label className="block">
          <span className={label}>Phone (optional)</span>
          <input
            className={input}
            type="tel"
            inputMode="numeric"
            maxLength={10}
            placeholder="10 digits"
            value={phone}
            onChange={(e) => setPhone(e.target.value.replace(/\D/g, "").slice(0, 10))}
          />
        </label>
        <label className="block">
          <span className={label}>Gender (optional)</span>
          <select className={input} value={gender} onChange={(e) => setGender(e.target.value as PatientGender | "")}>
            <option value="">Not given</option>
            <option value="female">Female</option>
            <option value="male">Male</option>
            <option value="other">Other</option>
          </select>
        </label>
      </div>
      <div role="status">
        {knownPatients.length > 0 && (
          <KnownPhoneHint phone={phone} patients={knownPatients} caseId={caseId} onUse={onUseExisting} />
        )}
      </div>
      <fieldset aria-describedby="new-patient-age-help">
        <legend className="sr-only">Age or date of birth (one is required)</legend>
        <div className="grid grid-cols-2 gap-2">
          <label className="block">
            <span className={label}>Age (years)</span>
            <input
              className={cn(input, (ageError || missing || mismatch) && "border-danger")}
              type="text"
              inputMode="numeric"
              maxLength={3}
              placeholder={`0 to ${MAX_PATIENT_AGE}`}
              value={age}
              aria-invalid={!!(ageError || missing || mismatch)}
              onChange={(e) => setAge(e.target.value.replace(/\D/g, "").slice(0, 3))}
              onBlur={() => setTouched((t) => ({ ...t, age: true }))}
            />
            {ageError && <span role="alert" className={fieldError}>{ageError}</span>}
          </label>
          <label className="block">
            <span className={label}>Date of birth</span>
            <input
              className={cn(input, (dobError || missing) && "border-danger")}
              type="date"
              max={clinicToday()}
              value={dateOfBirth}
              aria-invalid={!!(dobError || missing)}
              onChange={(e) => {
                setDateOfBirth(e.target.value);
                // The date of birth fills in the age; clearing it leaves the age alone.
                const filled = ageFieldFor(e.target.value);
                if (filled !== null) setAge(filled);
              }}
              onBlur={() => setTouched((t) => ({ ...t, dob: true }))}
            />
            {dobError && <span role="alert" className={fieldError}>{dobError}</span>}
          </label>
        </div>
        <p
          id="new-patient-age-help"
          role={missing || mismatch ? "alert" : undefined}
          className={missing || mismatch ? fieldError : "mt-1 text-xs text-muted-foreground"}
        >
          {missing ?? mismatch ?? AGE_OR_DOB_HELP}
        </p>
      </fieldset>
      {error && (
        <p role="alert" className="text-xs font-medium text-danger">
          {error}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          className="h-9 cursor-pointer rounded-lg border border-line px-3 text-sm font-semibold text-ink-2 hover:bg-muted"
        >
          Cancel
        </button>
        <button
          type="submit"
          disabled={saving}
          className="flex h-9 cursor-pointer items-center gap-1.5 rounded-lg bg-grove px-3.5 text-sm font-semibold text-white shadow-primary hover:bg-grove-hover disabled:opacity-60"
        >
          {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          {knownPatients.length > 0 ? "Add anyway" : "Add patient"}
        </button>
      </div>
    </form>
  );
}
