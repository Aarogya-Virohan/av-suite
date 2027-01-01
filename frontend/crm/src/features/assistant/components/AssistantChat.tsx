'use client';

import React, { useEffect, useId, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import {
  AlertCircle,
  ArrowLeft,
  BookOpen,
  CalendarDays,
  ExternalLink,
  HelpCircle,
  Info,
  Loader2,
  MessageSquareText,
  RotateCcw,
  Send,
  X,
} from 'lucide-react';
import { Button, Card, FieldLabel, inputClass, PageHeader, SegmentGroup, SegmentTab } from '../../../components/ui/brand';
import { cn } from '../../../lib/cn';
import {
  ASSISTANT_DISCLAIMER,
  ASSISTANT_INTENT_OPTIONS,
  ASSISTANT_MESSAGES,
  assistantMessageLength,
  createAssistantId,
  defaultDateRange,
  fetchAetherStatus,
  HELP_SECTION_OPTIONS,
  isRequestAborted,
  mapAssistantError,
  parseAssistantAnswer,
  PUBMED_TOPIC_OPTIONS,
  sendAssistantMessage,
  validateAssistantDateRange,
  type AssistantErrorInfo,
  type AssistantHelpSection,
  type AssistantIntent,
  type AssistantPubMedTopic,
  type AssistantSource,
} from '../api';

export interface AssistantMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  createdAt: string;
  sources?: AssistantSource[];
  status?: 'sent' | 'failed';
}

const CHAR_COUNTER_THRESHOLD = 1000;

const INTENT_ICONS: Record<AssistantIntent, React.ElementType> = {
  help: HelpCircle,
  pubmed: BookOpen,
  appointments: CalendarDays,
};

const QUICK_PROMPTS: {
  label: string;
  intent: AssistantIntent;
  section?: AssistantHelpSection;
  topic?: AssistantPubMedTopic;
  prompt: string;
}[] = [
  {
    label: 'How appointments work',
    intent: 'help',
    section: 'appointments',
    prompt: 'How can I review scheduled visits in Appointments?',
  },
  {
    label: 'Low back pain research',
    intent: 'pubmed',
    topic: 'low_back_pain',
    prompt: 'Share recent rehabilitation research on low back pain.',
  },
  {
    label: 'Upcoming schedule overview',
    intent: 'appointments',
    prompt: 'Give me an overview of appointments for the selected dates.',
  },
];

const BACK_LINK_CLASS =
  'inline-flex min-h-9 w-fit items-center gap-1.5 text-xs font-medium text-muted transition-colors hover:text-grove';

function formatMessageTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return new Intl.DateTimeFormat('en-IN', {
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  }).format(date);
}

export function AssistantChat() {
  const initialRange = useMemo(() => defaultDateRange(), []);
  const hintId = useId();
  const validationId = useId();

  const [conversationId, setConversationId] = useState<string>(() => createAssistantId());
  const [historyToken, setHistoryToken] = useState<string | null>(null);
  const [messages, setMessages] = useState<AssistantMessage[]>([]);
  const [disclaimer, setDisclaimer] = useState<string>(ASSISTANT_DISCLAIMER);
  const [maxQuestionCharacters, setMaxQuestionCharacters] = useState<number>(1000);

  const [intent, setIntent] = useState<AssistantIntent>('help');
  const [section, setSection] = useState<AssistantHelpSection>('appointments');
  const [topic, setTopic] = useState<AssistantPubMedTopic>('low_back_pain');
  const [dateFrom, setDateFrom] = useState<string>(initialRange.dateFrom);
  const [dateTo, setDateTo] = useState<string>(initialRange.dateTo);

  const [draft, setDraft] = useState('');
  const [isSending, setIsSending] = useState(false);
  const [sessionExpired, setSessionExpired] = useState(false);
  const [errorState, setErrorState] = useState<AssistantErrorInfo | null>(null);
  const [validationMessage, setValidationMessage] = useState<string | null>(null);

  const bottomRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const inFlightRef = useRef(false);
  const mountedRef = useRef(true);
  const sessionSeqRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      abortRef.current?.abort();
      abortRef.current = null;
      inFlightRef.current = false;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    fetchAetherStatus()
      .then((status) => {
        if (!cancelled && mountedRef.current) {
          setMaxQuestionCharacters(status.max_question_characters);
        }
      })
      .catch(() => {
        // Keep the default 1000-character limit if the status endpoint is unreachable.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (messages.length > 0 || isSending) {
      bottomRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'end' });
    }
  }, [messages.length, isSending]);

  const activeIntentMeta = useMemo(
    () => ASSISTANT_INTENT_OPTIONS.find((opt) => opt.value === intent),
    [intent],
  );

  const handleResetConversation = (preserveDraft = false) => {
    sessionSeqRef.current += 1;
    abortRef.current?.abort();
    abortRef.current = null;
    inFlightRef.current = false;

    setIsSending(false);
    setSessionExpired(false);
    setConversationId(createAssistantId());
    setHistoryToken(null);
    setMessages([]);
    setErrorState(null);
    setValidationMessage(null);
    if (!preserveDraft) {
      setDraft('');
    }
    textareaRef.current?.focus();
  };

  const handleSubmit = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (inFlightRef.current || isSending || sessionExpired) return;

    const trimmed = draft.trim();
    if (!trimmed) {
      setValidationMessage('Please type a question before sending.');
      textareaRef.current?.focus();
      return;
    }
    if (assistantMessageLength(trimmed) > maxQuestionCharacters) {
      setValidationMessage(ASSISTANT_MESSAGES.tooLong);
      textareaRef.current?.focus();
      return;
    }
    if (intent === 'appointments') {
      const dateError = validateAssistantDateRange(dateFrom, dateTo);
      if (dateError) {
        setValidationMessage(dateError);
        return;
      }
    }

    const requestSeq = sessionSeqRef.current;
    const controller = new AbortController();
    abortRef.current = controller;
    inFlightRef.current = true;

    const userMessageId = createAssistantId();
    const userMessage: AssistantMessage = {
      id: userMessageId,
      role: 'user',
      text: trimmed,
      createdAt: new Date().toISOString(),
      status: 'sent',
    };

    setValidationMessage(null);
    setErrorState(null);
    setMessages((prev) => [...prev, userMessage]);
    setDraft('');
    setIsSending(true);

    try {
      const response = await sendAssistantMessage(
        {
          conversation_id: conversationId,
          idempotency_key: createAssistantId(),
          intent,
          message: trimmed,
          history_token: historyToken,
          section: intent === 'help' ? section : null,
          topic: intent === 'pubmed' ? topic : null,
          date_from: intent === 'appointments' ? dateFrom : null,
          date_to: intent === 'appointments' ? dateTo : null,
        },
        controller.signal,
      );

      if (!mountedRef.current || sessionSeqRef.current !== requestSeq) return;

      const resolvedDisclaimer = response.disclaimer?.trim() || ASSISTANT_DISCLAIMER;
      const parsed = parseAssistantAnswer(response.answer, resolvedDisclaimer);

      setDisclaimer(resolvedDisclaimer);
      setHistoryToken(response.history_token ?? null);

      const assistantMessage: AssistantMessage = {
        id: createAssistantId(),
        role: 'assistant',
        text: parsed.text,
        createdAt: new Date().toISOString(),
        sources: parsed.sources,
      };
      setMessages((prev) => [...prev, assistantMessage]);
    } catch (err) {
      if (!mountedRef.current || sessionSeqRef.current !== requestSeq || isRequestAborted(err)) {
        return;
      }

      const mapped = mapAssistantError(err);
      if (mapped.resetConversationRequired) {
        setHistoryToken(null);
        setSessionExpired(true);
      }

      setMessages((prev) =>
        prev.map((msg) => (msg.id === userMessageId ? { ...msg, status: 'failed' } : msg)),
      );
      setDraft((current) => (current.length === 0 ? trimmed : current));
      setErrorState(mapped);
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
      }
      if (sessionSeqRef.current === requestSeq) {
        inFlightRef.current = false;
        if (mountedRef.current) {
          setIsSending(false);
        }
      }
    }
  };

  const handleQuickPrompt = (item: (typeof QUICK_PROMPTS)[number]) => {
    if (inFlightRef.current || isSending) return;
    setIntent(item.intent);
    if (item.section) setSection(item.section);
    if (item.topic) setTopic(item.topic);
    setDraft(item.prompt);
    setValidationMessage(null);
    setErrorState(null);
    textareaRef.current?.focus();
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.nativeEvent.isComposing) return;
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      void handleSubmit();
    }
  };

  const showNewConversation = messages.length > 0 || errorState !== null;
  const describedBy = validationMessage ? `${validationId} ${hintId}` : hintId;
  const draftLength = assistantMessageLength(draft);
  const showCharCount = draftLength >= CHAR_COUNTER_THRESHOLD;

  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-4">
      <div className="space-y-2.5">
        <Link href="/dashboard" className={BACK_LINK_CLASS}>
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Back to CRM</span>
        </Link>

        <PageHeader
          title="Assistant"
          subtitle="Clinic guidance, rehabilitation research summaries, and schedule overview."
          actions={
            showNewConversation ? (
              <Button type="button" variant="secondary" onClick={() => handleResetConversation(false)}>
                <RotateCcw className="h-4 w-4" aria-hidden="true" />
                <span>New conversation</span>
              </Button>
            ) : null
          }
        />
      </div>

      {/* Persistent Disclaimer */}
      <div
        role="note"
        data-testid="assistant-disclaimer"
        className="flex items-start gap-2.5 rounded-xl border border-line bg-logo-teal-wash/55 px-3.5 py-2.5 text-xs leading-relaxed text-ink-2"
      >
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-logo-teal-ink" aria-hidden="true" />
        <p>{disclaimer}</p>
      </div>

      {/* Conversation Surface */}
      <Card className="flex min-h-[460px] flex-col overflow-hidden md:h-[calc(100dvh-16rem)] md:min-h-[520px] md:max-h-[760px]">
        {/* Intent & Context Controls */}
        <div className="space-y-3 border-b border-line bg-canvas/55 px-4 py-3.5 md:px-6">
          <div className="flex flex-col gap-2 lg:flex-row lg:items-center lg:justify-between">
            <SegmentGroup aria-label="Assistant topic mode" className="w-full lg:w-auto">
              {ASSISTANT_INTENT_OPTIONS.map((option) => (
                <SegmentTab
                  key={option.value}
                  active={intent === option.value}
                  icon={INTENT_ICONS[option.value]}
                  onClick={() => {
                    setIntent(option.value);
                    setValidationMessage(null);
                  }}
                >
                  {option.label}
                </SegmentTab>
              ))}
            </SegmentGroup>

            {activeIntentMeta && (
              <p className="text-xs text-muted lg:text-right">{activeIntentMeta.description}</p>
            )}
          </div>

          {intent === 'help' && (
            <div className="max-w-xs">
              <FieldLabel htmlFor="assistant-help-section">CRM area</FieldLabel>
              <select
                id="assistant-help-section"
                value={section}
                onChange={(e) => setSection(e.target.value as AssistantHelpSection)}
                disabled={isSending}
                className={inputClass}
              >
                {HELP_SECTION_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
          )}

          {intent === 'pubmed' && (
            <div className="max-w-xs">
              <FieldLabel htmlFor="assistant-pubmed-topic">Research topic</FieldLabel>
              <select
                id="assistant-pubmed-topic"
                value={topic}
                onChange={(e) => setTopic(e.target.value as AssistantPubMedTopic)}
                disabled={isSending}
                className={inputClass}
              >
                {PUBMED_TOPIC_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
          )}

          {intent === 'appointments' && (
            <div className="space-y-1.5">
              <div className="grid max-w-md grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <FieldLabel htmlFor="assistant-date-from">From date</FieldLabel>
                  <input
                    id="assistant-date-from"
                    type="date"
                    value={dateFrom}
                    onChange={(e) => {
                      setDateFrom(e.target.value);
                      if (validationMessage) setValidationMessage(null);
                    }}
                    disabled={isSending}
                    className={inputClass}
                  />
                </div>
                <div>
                  <FieldLabel htmlFor="assistant-date-to">To date</FieldLabel>
                  <input
                    id="assistant-date-to"
                    type="date"
                    value={dateTo}
                    onChange={(e) => {
                      setDateTo(e.target.value);
                      if (validationMessage) setValidationMessage(null);
                    }}
                    disabled={isSending}
                    className={inputClass}
                  />
                </div>
              </div>
              <p className="text-xs text-muted">Choose a range of up to 31 days.</p>
            </div>
          )}
        </div>

        {/* Message List */}
        <div
          role="log"
          aria-live="polite"
          aria-relevant="additions"
          aria-label="Assistant conversation"
          className="flex-1 overflow-y-auto px-4 py-5 md:px-6"
        >
          {messages.length === 0 ? (
            <div
              data-testid="assistant-empty-state"
              className="mx-auto flex h-full max-w-lg flex-col items-center justify-center py-8 text-center"
            >
              <span className="grid h-11 w-11 place-items-center rounded-xl bg-grove-wash text-grove">
                <MessageSquareText className="h-5 w-5" strokeWidth={1.8} aria-hidden="true" />
              </span>
              <h2 className="mt-4 font-display text-lg font-bold text-ink">
                Welcome to your clinic assistant
              </h2>
              <p className="mt-1.5 text-sm leading-relaxed text-muted">
                Choose a topic above and ask a question about using the CRM, rehabilitation research, or your upcoming schedule.
              </p>

              <div className="mt-5 flex flex-wrap justify-center gap-2">
                {QUICK_PROMPTS.map((item) => (
                  <button
                    key={item.label}
                    type="button"
                    onClick={() => handleQuickPrompt(item)}
                    className="min-h-10 cursor-pointer rounded-full border border-line bg-canvas px-3.5 py-2 text-xs font-semibold text-ink-2 transition-colors hover:border-teal-300 hover:bg-grove-wash/50 hover:text-ink"
                  >
                    {item.label}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="space-y-5">
              {messages.map((message) => {
                const isUser = message.role === 'user';
                const isFailed = isUser && message.status === 'failed';
                return (
                  <div
                    key={message.id}
                    data-role={message.role}
                    data-status={message.status}
                    className={cn('flex flex-col gap-1.5', isUser ? 'items-end' : 'items-start')}
                  >
                    <div className="flex items-center gap-2 px-1 text-[11px] text-muted">
                      <span className="font-semibold text-ink-2">{isUser ? 'You' : 'Assistant'}</span>
                      <span aria-hidden="true">·</span>
                      <span className="tabular-nums">{formatMessageTime(message.createdAt)}</span>
                      {isFailed && (
                        <>
                          <span aria-hidden="true">·</span>
                          <span className="font-medium text-danger">Not sent</span>
                        </>
                      )}
                    </div>

                    <div
                      className={cn(
                        'max-w-[90%] space-y-3 rounded-2xl px-4 py-3 text-sm leading-relaxed sm:max-w-[82%]',
                        isUser
                          ? cn(
                              'rounded-tr-md bg-grove text-white',
                              isFailed && 'opacity-80',
                            )
                          : 'rounded-tl-md border border-line bg-canvas/70 text-ink',
                      )}
                    >
                      <p className="whitespace-pre-wrap break-words">{message.text}</p>

                      {!isUser && message.sources && message.sources.length > 0 && (
                        <div className="border-t border-line pt-2.5">
                          <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted">
                            Sources
                          </p>
                          <ul className="space-y-1.5">
                            {message.sources.map((source, index) => (
                              <li key={`${source.title}-${index}`} className="text-[13px] leading-snug">
                                {source.url ? (
                                  <a
                                    href={source.url}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="inline-flex items-start gap-1.5 font-medium text-grove underline-offset-2 hover:text-grove-hover hover:underline"
                                  >
                                    <span className="break-words">{source.title}</span>
                                    <ExternalLink className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                                    <span className="sr-only">(opens in a new tab)</span>
                                  </a>
                                ) : (
                                  <span className="text-ink-2">
                                    {source.title}
                                    {source.note ? <span className="text-muted"> — {source.note}</span> : null}
                                  </span>
                                )}
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}

              {isSending && (
                <div className="flex flex-col items-start gap-1.5" data-testid="assistant-loading">
                  <span className="px-1 text-[11px] font-semibold text-ink-2">Assistant</span>
                  <div className="inline-flex items-center gap-2 rounded-2xl rounded-tl-md border border-line bg-canvas/70 px-4 py-3 text-sm text-muted">
                    <Loader2 className="h-4 w-4 animate-spin text-grove" aria-hidden="true" />
                    <span>Preparing a reply...</span>
                  </div>
                </div>
              )}
            </div>
          )}

          <div ref={bottomRef} />
        </div>

        {/* Status / Error Banner */}
        {errorState && (
          <div
            role="alert"
            data-testid={`assistant-error-${errorState.kind}`}
            className={cn(
              'mx-4 mb-3 flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-sm md:mx-6',
              errorState.kind === 'usage_limit'
                ? 'border-warn/30 bg-warn-wash text-warn'
                : 'border-danger/25 bg-danger-wash text-danger',
            )}
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <div className="min-w-0 flex-1 space-y-1">
              <p className="leading-snug">{errorState.message}</p>
              {errorState.kind === 'no_access' && (
                <Link
                  href="/dashboard"
                  className="inline-flex items-center gap-1 text-xs font-semibold underline underline-offset-2"
                >
                  <span>Back to CRM</span>
                </Link>
              )}
              {errorState.kind === 'session_expired' && (
                <button
                  type="button"
                  onClick={() => handleResetConversation(true)}
                  className="inline-flex cursor-pointer items-center gap-1 text-xs font-semibold underline underline-offset-2"
                >
                  <span>Start new conversation</span>
                </button>
              )}
            </div>
            {errorState.kind !== 'session_expired' && (
              <button
                type="button"
                onClick={() => setErrorState(null)}
                aria-label="Dismiss message"
                className="shrink-0 cursor-pointer rounded-md p-0.5 opacity-75 transition-opacity hover:opacity-100"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            )}
          </div>
        )}

        {/* Message Composer */}
        <form
          onSubmit={(e) => void handleSubmit(e)}
          className="space-y-2 border-t border-line bg-card px-4 py-3.5 md:px-6 md:py-4"
        >
          <div className="flex items-center justify-between gap-2">
            <FieldLabel htmlFor="assistant-message-input">Your question</FieldLabel>
            {showCharCount && (
              <span className="mb-1.5 text-[11px] tabular-nums text-muted">
                {draftLength} / {maxQuestionCharacters}
              </span>
            )}
          </div>
          <div className="flex flex-col gap-2.5 sm:flex-row sm:items-end">
            <textarea
              ref={textareaRef}
              id="assistant-message-input"
              rows={2}
              value={draft}
              disabled={isSending || sessionExpired}
              aria-invalid={Boolean(validationMessage)}
              aria-describedby={describedBy}
              onChange={(e) => {
                setDraft(e.target.value);
                if (validationMessage) setValidationMessage(null);
              }}
              onKeyDown={handleKeyDown}
              placeholder="Ask a general question..."
              className={cn(
                inputClass,
                'min-h-[64px] flex-1 resize-none py-2.5 leading-relaxed',
              )}
            />
            <Button
              type="submit"
              disabled={isSending || sessionExpired || draft.trim().length === 0}
              className="w-full shrink-0 sm:w-auto"
            >
              {isSending ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  <span>Sending...</span>
                </>
              ) : (
                <>
                  <Send className="h-4 w-4" aria-hidden="true" />
                  <span>Send</span>
                </>
              )}
            </Button>
          </div>

          {validationMessage && (
            <p id={validationId} role="alert" className="text-xs font-medium text-danger">
              {validationMessage}
            </p>
          )}

          <p id={hintId} className="text-xs text-muted">
            Questions are limited to {maxQuestionCharacters.toLocaleString()} characters; token limits may also apply. Avoid entering patient names, phone numbers, or other personal identifiers. Press Enter to send, Shift+Enter for a new line.
          </p>
        </form>
      </Card>
    </div>
  );
}

export function AssistantNoAccessState() {
  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col gap-4">
      <Link href="/dashboard" className={BACK_LINK_CLASS}>
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
        <span>Back to CRM</span>
      </Link>
      <Card className="space-y-3 p-8 text-center">
        <span className="mx-auto grid h-12 w-12 place-items-center rounded-2xl bg-info-wash text-info">
          <Info className="h-6 w-6" aria-hidden="true" />
        </span>
        <h1 className="font-display text-lg font-bold text-ink">Not part of your access</h1>
        <p className="text-sm text-muted">{ASSISTANT_MESSAGES.noAccess}</p>
      </Card>
    </div>
  );
}

export function AssistantUnavailableState() {
  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col gap-4">
      <Link href="/dashboard" className={BACK_LINK_CLASS}>
        <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
        <span>Back to CRM</span>
      </Link>
      <Card className="space-y-3 p-8 text-center">
        <span className="mx-auto grid h-12 w-12 place-items-center rounded-2xl bg-info-wash text-info">
          <Info className="h-6 w-6" aria-hidden="true" />
        </span>
        <h1 className="font-display text-lg font-bold text-ink">Assistant unavailable</h1>
        <p className="text-sm text-muted">{ASSISTANT_MESSAGES.disabled}</p>
      </Card>
    </div>
  );
}
