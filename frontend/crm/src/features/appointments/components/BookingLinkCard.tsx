'use client';

import React, { useRef } from 'react';
import { Copy, Download, ExternalLink, Printer } from 'lucide-react';
import { QRCodeCanvas } from 'qrcode.react';
import { toast } from 'sonner';
import { Button, Card } from '../../../components/ui/brand';

const QR_PIXELS = 640;
const CAPTION = 'Scan to book a visit';

/** Breaks a long clinic name into lines that fit the picture. */
function wrap(context: CanvasRenderingContext2D, text: string, width: number): string[] {
  const lines: string[] = [];
  for (const word of text.split(/\s+/).filter(Boolean)) {
    const last = lines[lines.length - 1];
    if (last && context.measureText(`${last} ${word}`).width <= width) lines[lines.length - 1] = `${last} ${word}`;
    else lines.push(word);
  }
  return lines;
}

/** The QR code with the clinic's name under it, as a PNG data address. */
export function qrPicture(code: HTMLCanvasElement, clinicName: string): string | null {
  const margin = 48;
  const width = QR_PIXELS + margin * 2;
  const canvas = document.createElement('canvas');
  const context = canvas.getContext('2d');
  if (!context) return null;
  const nameFont = 'bold 40px system-ui, sans-serif';
  context.font = nameFont;
  const lines = wrap(context, clinicName, QR_PIXELS);
  canvas.width = width;
  canvas.height = margin + QR_PIXELS + 36 + lines.length * 50 + 44 + margin;
  context.fillStyle = '#ffffff';
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(code, margin, margin, QR_PIXELS, QR_PIXELS);
  context.textAlign = 'center';
  context.textBaseline = 'top';
  context.fillStyle = '#0b1238';
  context.font = nameFont;
  lines.forEach((line, i) => context.fillText(line, width / 2, margin + QR_PIXELS + 36 + i * 50, QR_PIXELS));
  context.font = '28px system-ui, sans-serif';
  context.fillText(CAPTION, width / 2, margin + QR_PIXELS + 36 + lines.length * 50 + 8);
  return canvas.toDataURL('image/png');
}

/** The clinic's one patient form: its link and QR code. */
export function BookingLinkCard({ url, clinicName }: { url: string | null; clinicName: string }) {
  const box = useRef<HTMLDivElement>(null);

  const copy = async () => {
    if (!url) return;
    try {
      await navigator.clipboard.writeText(url);
      toast.success('Link copied');
    } catch {
      toast.error('Could not copy. Select the link and copy it.');
    }
  };

  const download = () => {
    const code = box.current?.querySelector('canvas');
    const picture = code ? qrPicture(code, clinicName) : null;
    if (!picture) {
      toast.error('Could not make the picture. Please try again.');
      return;
    }
    const link = document.createElement('a');
    link.href = picture;
    link.download = `${clinicName.replace(/[^A-Za-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'clinic'}-booking-QR.png`;
    link.click();
  };

  return (
    <Card className="max-w-2xl space-y-6 p-6">
      <div className="relative space-y-4 overflow-hidden rounded-2xl bg-[radial-gradient(90%_120%_at_100%_0%,#1d5a5a_0%,rgba(29,90,90,0)_55%),linear-gradient(135deg,#0b1238_0%,#13235a_60%,#1b4a54_100%)] p-6 text-white shadow-hero">
        <span
          aria-hidden="true"
          className="pointer-events-none absolute -right-8 -top-10 h-28 w-28 rounded-full bg-gradient-to-br from-fresh to-[#0b665a] opacity-50"
        />
        <h3 className="relative text-lg font-bold">Patient form and booking link</h3>
        <p className="relative text-xs text-[#c3c9e6]">
          One link for new and returning patients. Share it, or keep the QR code at reception.
        </p>
        <div className="relative flex flex-wrap items-center gap-2">
          <input
            type="text"
            value={url ?? 'Loading your booking link...'}
            readOnly
            aria-label="Public booking link"
            className="min-w-0 flex-1 basis-56 rounded-[10px] border border-white/20 bg-white/10 px-3 py-2 text-xs text-white focus:outline-none"
          />
          <button
            type="button"
            onClick={copy}
            disabled={!url}
            className="flex cursor-pointer items-center gap-1.5 rounded-[10px] bg-lime px-3.5 py-2 text-xs font-bold text-midnight transition-colors hover:bg-[#d3ff9a] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Copy className="h-3.5 w-3.5" />
            <span>Copy</span>
          </button>
          <a
            href={url ?? undefined}
            aria-disabled={!url}
            target="_blank"
            rel="noreferrer"
            className="flex cursor-pointer items-center gap-1 rounded-[10px] bg-white/15 px-3 py-2 text-xs font-bold text-white hover:bg-white/25"
          >
            <ExternalLink className="h-3.5 w-3.5" />
            <span>Preview</span>
          </a>
        </div>
      </div>

      {url && (
        <div className="space-y-3">
          <div ref={box} className="print-area flex flex-col items-center gap-3 rounded-2xl border border-line bg-white p-6 text-center" data-testid="booking-qr">
            <QRCodeCanvas value={url} size={QR_PIXELS} marginSize={1} fgColor="#0b1238" style={{ width: 220, height: 220 }} />
            <p className="break-words text-base font-bold text-[#0b1238]">{clinicName}</p>
            <p className="text-xs text-[#454b66]">{CAPTION}</p>
          </div>
          <div className="flex flex-wrap justify-center gap-2">
            <Button variant="secondary" onClick={download}>
              <Download className="h-4 w-4" />
              <span>Download QR</span>
            </Button>
            <Button variant="secondary" onClick={() => window.print()}>
              <Printer className="h-4 w-4" />
              <span>Print</span>
            </Button>
          </div>
        </div>
      )}
    </Card>
  );
}
