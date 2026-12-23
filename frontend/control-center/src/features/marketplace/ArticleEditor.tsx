'use client';

import React, { useMemo, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { ArrowLeft, Loader2, Trash2 } from 'lucide-react';
import { toast } from 'sonner';
import { Badge, Button, Card, CardHeader, PageHeader } from '@/components/ui/brand';
import { errorMessage } from '@/lib/platform-api/errors';
import { POST_KINDS, POST_STATUS, STORE_LIMITS, type ContentPost, type ContentPostUpdate, type PostKind } from '@/lib/platform-api/types';
import { useCan } from '@/store/session';
import { ArticlePreview, SeoChecklist } from './ArticleSide';
import { BlockEditor } from './BlockEditor';
import { ConfirmDialog } from './ConfirmDialog';
import { GeneralMessage, PairRows, SelectField, TextField } from './fields';
import { articleBody, articleForm, changedFields, isPublished } from './forms';
import { useDeletePost, useSavePost } from './hooks';
import { PictureField } from './PictureField';
import { useStoreForm } from './useForm';
import { useLeaveGuard } from './useLeaveGuard';

const LIST_PATH = '/marketplace/articles';
const FIELDS = ['kind', 'title', 'slug', 'summary', 'topic', 'reader', 'author_name', 'cover_image_path', 'cover_alt', 'blocks', 'questions', 'seo_title', 'seo_description'];

/** `post` null = new article. */
export function ArticleEditor({ post: initialPost }: { post: ContentPost | null }) {
  const router = useRouter();
  const canEdit = useCan('platform.store.manage');
  const [post, setPost] = useState(initialPost);
  const { form, errors, message, busy, update, accept, showServerError, onBusy } = useStoreForm(() => articleForm(initialPost ?? undefined));
  /** What the server has. Compared with the form to find unsaved changes. */
  const [saved, setSaved] = useState(() => articleBody(articleForm(initialPost ?? undefined)).body);
  const save = useSavePost(post?.id ?? null);
  const remove = useDeletePost(post?.id ?? '');
  const [confirming, setConfirming] = useState(false);

  const current = useMemo(() => articleBody(form), [form]);
  const changes = useMemo(() => changedFields(saved, current.body), [saved, current]);
  const dirty = canEdit && Object.keys(changes).length > 0;
  const guard = useLeaveGuard(dirty);
  const published = isPublished(post);
  const pending = save.isPending || remove.isPending;

  const submit = async (publish: boolean) => {
    if (!accept(current.errors)) {
      toast.error('Please check the marked fields.');
      return;
    }
    const status = publish ? { status: POST_STATUS.published } : {};
    const body: ContentPostUpdate = post ? { ...changes, ...status } : { ...current.body, status: POST_STATUS.notPublished, ...status };
    if (Object.keys(body).length === 0) {
      toast.success('Everything is saved.');
      return;
    }
    try {
      const answer = await save.mutateAsync(body);
      toast.success(publish ? 'Published.' : 'Saved.');
      if (!post) {
        await guard.release();
        router.replace(`${LIST_PATH}/${answer.id}`);
        return;
      }
      setSaved(current.body);
      setPost(answer);
    } catch (error) {
      showServerError(error, FIELDS);
      toast.error(errorMessage(error));
    }
  };

  /** Only the status is sent: unsaved text stays in the editor. */
  const unpublish = async () => {
    try {
      setPost(await save.mutateAsync({ status: POST_STATUS.notPublished }));
      toast.success('The article is no longer on the website.');
    } catch (error) {
      toast.error(errorMessage(error));
    }
  };

  const confirmDelete = async () => {
    try {
      await remove.mutateAsync(undefined);
      toast.success('Deleted.');
      await guard.release();
      router.replace(LIST_PATH);
    } catch (error) {
      setConfirming(false);
      toast.error(errorMessage(error));
    }
  };

  const slugChanged = published && form.slug.trim() !== saved.slug;
  const locked = pending || busy;

  return (
    <div className="space-y-6">
      <Link href={LIST_PATH} className="inline-flex min-h-10 items-center gap-1.5 text-sm font-semibold text-ink-2 hover:text-ink">
        <ArrowLeft className="h-4 w-4" />
        Articles
      </Link>
      <PageHeader title={post ? saved.title : 'New article'} />
      <div className="flex flex-wrap items-center gap-2.5">
        <Badge tone={published ? 'ok' : 'neutral'}>{published ? 'Published' : 'Not published'}</Badge>
        {dirty ? <span className="text-xs text-muted">Unsaved changes</span> : null}
        {canEdit ? (
          <div className="ml-auto flex flex-wrap gap-2.5">
            {post && !published ? (
              <Button type="button" variant="ghost" disabled={locked} onClick={() => setConfirming(true)}>
                <Trash2 className="h-4 w-4" />
                Delete
              </Button>
            ) : null}
            {published ? (
              <Button type="button" variant="secondary" disabled={locked} onClick={unpublish}>
                Unpublish
              </Button>
            ) : null}
            <Button type="button" variant={published ? 'primary' : 'secondary'} disabled={locked} onClick={() => submit(false)}>
              {save.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              {busy ? 'Picture is uploading' : 'Save'}
            </Button>
            {published ? null : (
              <Button type="button" disabled={locked} onClick={() => submit(true)}>
                Publish
              </Button>
            )}
          </div>
        ) : null}
      </div>
      <GeneralMessage>{message}</GeneralMessage>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
        <fieldset disabled={!canEdit || pending} className="min-w-0 space-y-6">
          <Card className="space-y-5 p-5">
            <CardHeader title="About this article" />
            <TextField label="Title" value={form.title} max={STORE_LIMITS.name} error={errors.title} onChange={(v) => update('title', v)} />
            <TextField
              label="Slug"
              value={form.slug}
              max={160}
              error={errors.slug}
              hint={slugChanged ? 'This article is published. After this change, old links to it stop working.' : 'The last part of the web address.'}
              onChange={(v) => update('slug', v)}
            />
            <TextField label="Summary" rows={3} value={form.summary} max={STORE_LIMITS.text} error={errors.summary} onChange={(v) => update('summary', v)} />
            <div className="grid gap-5 sm:grid-cols-2">
              <SelectField label="Type" value={form.kind} error={errors.kind} onChange={(v) => update('kind', v as PostKind)}>
                {POST_KINDS.map((kind) => (
                  <option key={kind} value={kind}>
                    {kind === 'article' ? 'Article' : 'Newsletter'}
                  </option>
                ))}
              </SelectField>
              <TextField label="Topic" value={form.topic} max={80} error={errors.topic} onChange={(v) => update('topic', v)} />
              <TextField label="Written for" value={form.reader} max={120} error={errors.reader} hint="For example: Patients" onChange={(v) => update('reader', v)} />
              <TextField label="Author" value={form.author_name} max={120} error={errors.author_name} onChange={(v) => update('author_name', v)} />
            </div>
            <PictureField label="Cover picture" picture={form.cover} alt={form.cover_alt} error={errors.cover_image_path} onBusy={onBusy} onChange={(p) => update('cover', p, 'cover_image_path')} />
            <TextField label="Cover picture description" value={form.cover_alt} max={255} error={errors.cover_alt} onChange={(v) => update('cover_alt', v)} />
          </Card>
          <Card className="p-5">
            <CardHeader title="Content" />
            <BlockEditor blocks={form.blocks} errors={errors} onBusy={onBusy} onChange={(change) => update('blocks', change)} />
          </Card>
          <Card className="p-5">
            <PairRows
              title="Questions and answers"
              addLabel="Add question"
              name="questions"
              firstLabel="Question"
              secondLabel="Answer"
              firstMax={STORE_LIMITS.text}
              max={STORE_LIMITS.list}
              rows={form.questions}
              errors={errors}
              onChange={(change) => update('questions', change)}
            />
          </Card>
        </fieldset>
        <div className="min-w-0 space-y-6 lg:sticky lg:top-20">
          <SeoChecklist form={form} />
          <Card className="p-5">
            <fieldset disabled={!canEdit || pending} className="min-w-0 space-y-4">
              <TextField label="Title for search engines" value={form.seo_title} max={255} error={errors.seo_title} hint="Empty = the article title." onChange={(v) => update('seo_title', v)} />
              <TextField label="Description for search engines" rows={3} value={form.seo_description} max={STORE_LIMITS.text} error={errors.seo_description} hint="Empty = the summary." onChange={(v) => update('seo_description', v)} />
            </fieldset>
          </Card>
        </div>
      </div>
      <ArticlePreview form={form} />

      {confirming ? (
        <ConfirmDialog
          title="Delete this article?"
          text="The text and its settings are removed. This cannot be undone."
          confirmLabel="Delete"
          cancelLabel="Keep"
          pending={remove.isPending}
          onConfirm={confirmDelete}
          onCancel={() => setConfirming(false)}
        />
      ) : null}
      {guard.asking ? (
        <ConfirmDialog title="Leave without saving?" text="Your latest changes are not saved yet." confirmLabel="Leave" cancelLabel="Stay" onConfirm={guard.leave} onCancel={guard.stay} />
      ) : null}
    </div>
  );
}
