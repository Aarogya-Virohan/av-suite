'use client';

import React from 'react';
import { MessageSquare } from 'lucide-react';
import { useAuthStore } from '../../store';
import { useClinicSettings } from '../../features/settings/api';
import { hasCapability } from '../../config/permissions';
import { whatsappDigits } from '../../lib/phone';

interface WhatsAppButtonProps {
  phone?: string | null;
  name: string;
  message?: string;
  /** Shown as "Patient ID: ADP-000003" in the prefilled text. */
  patientId?: string | null;
  className?: string;
}

export function openWhatsApp(
  phone: string | null | undefined,
  name: string,
  message?: string,
  clinicName?: string | null,
  patientId?: string | null,
) {
  // The stored number is E.164; the link carries its digits only, country code included.
  // No readable number = nothing to open.
  const formattedPhone = whatsappDigits(phone);
  if (!formattedPhone) return;
  // Neutral greeting from the user's own clinic. It used to say "reminder for
  // your appointment with Aarogya Virohan Clinic" for every clinic, even where
  // no appointment existed. The text opens in WhatsApp for staff to edit.
  const greeting = clinicName ? `Hi ${name}, greetings from ${clinicName}.` : `Hi ${name},`;
  const defaultText = message || (patientId ? `${greeting}\nPatient ID: ${patientId}` : greeting);
  const url = `https://wa.me/${formattedPhone}?text=${encodeURIComponent(defaultText)}`;
  window.open(url, '_blank');
}

export function WhatsAppButton({ phone, name, message, patientId, className = '' }: WhatsAppButtonProps) {
  const authClinic = useAuthStore((s) => s.clinic);
  const { data: clinicSettings } = useClinicSettings(!authClinic?.name && hasCapability('settings.view'));
  const clinicName = authClinic?.name || clinicSettings?.name || null;
  return (
    <button
      type="button"
      onClick={(e) => {
        e.stopPropagation();
        openWhatsApp(phone, name, message, clinicName, patientId);
      }}
      className={`px-2 py-1 bg-[#10b981] hover:bg-[#059669] text-white rounded text-xs font-semibold flex items-center gap-1 cursor-pointer transition-colors shadow-xs shrink-0 whitespace-nowrap max-md:min-h-10 max-md:min-w-10 max-md:justify-center max-md:px-3 ${className}`}
      title={`Send WhatsApp message to ${name}`}
    >
      <MessageSquare className="w-3.5 h-3.5" />
      <span>WA</span>
    </button>
  );
}
