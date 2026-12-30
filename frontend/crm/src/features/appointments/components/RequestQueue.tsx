'use client';

import React from 'react';
import { CalendarClock, Clock, Paperclip, Phone, PhoneCall } from 'lucide-react';
import { Avatar, Badge, type BadgeTone, Button, Card } from '../../../components/ui/brand';
import { WhatsAppButton } from '../../../components/ui/WhatsAppButton';
import { displayPhone } from '../../../lib/phone';
import { staffLanguageName, useStaffLanguageNames } from '../../../lib/i18n';
import { requestKind, STATUS_LABEL, type FormRequest } from '../requests';

const TONE: Record<FormRequest['status'], BadgeTone> = { pending: 'warn', approved: 'ok', rejected: 'neutral' };

/** One list for both kinds of patient form: visit requests and "please contact". */
export function RequestQueue({
  requests,
  onReview,
  emptyText = 'No patient forms yet.',
}: {
  requests: FormRequest[];
  onReview: (req: FormRequest) => void;
  emptyText?: string;
}) {
  useStaffLanguageNames();
  if (requests.length === 0) {
    return (
      <Card className="p-10 text-center">
        <Clock className="mx-auto h-8 w-8 text-slate-300" />
        <p className="mt-2 text-sm text-muted">{emptyText}</p>
      </Card>
    );
  }
  return (
    <ul className="space-y-3">
      {requests.map((req) => {
        const language = staffLanguageName(req.preferred_language);
        const Kind = req.preferred_date ? CalendarClock : PhoneCall;
        return (
          <li key={req.id}>
            <Card className="flex flex-col items-start justify-between gap-4 p-5 md:flex-row md:items-center">
              <div className="flex min-w-0 gap-4">
                <Avatar name={req.name} size={40} />
                <div className="min-w-0 space-y-2">
                  <div className="flex flex-wrap items-center gap-2.5">
                    <h3 className="break-words text-[15px] font-semibold text-ink">{req.name}</h3>
                    <Badge tone={TONE[req.status] ?? 'neutral'}>{STATUS_LABEL[req.status] ?? req.status}</Badge>
                  </div>
                  <p className="flex items-center gap-1.5 text-sm font-semibold text-grove" data-testid="request-kind">
                    <Kind className="h-4 w-4 shrink-0" aria-hidden="true" />
                    {requestKind(req)}
                  </p>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-muted">
                    <span className="flex items-center gap-1">
                      <Phone className="h-3.5 w-3.5" aria-hidden="true" />
                      <strong className="font-semibold text-ink-2">{displayPhone(req.phone)}</strong>
                    </span>
                    <WhatsAppButton phone={req.phone} name={req.name} />
                    {language && <span data-testid="request-language">Language: {language}</span>}
                    {!!req.document_count && (
                      <span className="flex items-center gap-1">
                        <Paperclip className="h-3.5 w-3.5" aria-hidden="true" />
                        {req.document_count} {req.document_count === 1 ? 'document' : 'documents'}
                      </span>
                    )}
                  </div>
                  {req.chief_complaint && (
                    <p className="break-words rounded-lg border border-line bg-canvas px-3 py-2 text-xs text-ink-2">
                      <strong className="font-semibold text-ink">Complaint:</strong> {req.chief_complaint}
                    </p>
                  )}
                </div>
              </div>
              <Button
                variant={req.status === 'pending' ? 'primary' : 'secondary'}
                className="shrink-0 px-3.5 text-xs md:h-9"
                onClick={() => onReview(req)}
                aria-label={`${req.status === 'pending' ? 'Review' : 'View'} the form of ${req.name}`}
              >
                {req.status === 'pending' ? 'Review' : 'View'}
              </Button>
            </Card>
          </li>
        );
      })}
    </ul>
  );
}
