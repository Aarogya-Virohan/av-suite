import { Bell } from 'lucide-react';

/** Updates from AV Suite (Control Center banners come in a later release). */
export function Updates() {
  return (
    <section aria-labelledby="updates-title" className="raised p-5">
      <div className="flex items-center gap-3">
        <span className="tile-teal grid h-9 w-9 place-items-center rounded-xl">
          <Bell className="h-4 w-4" />
        </span>
        <h2 id="updates-title" className="font-display text-base font-bold text-ink">
          Updates
        </h2>
      </div>
      <p className="mt-4 rounded-xl border border-dashed border-line bg-canvas/60 px-4 py-6 text-center text-sm text-muted">
        No updates right now.
      </p>
    </section>
  );
}
