import { Letterhead, PatientBox } from "./ReportHeader"
import ViewSection from "./ViewSection"
import SynthesisPanel from "./SynthesisPanel"
import SignaturePanel from "./SignaturePanel"

import { PostureReport } from "@/types/posture"
import { asset } from "@/lib/hub"

interface Props {
  data: PostureReport
}

// Footer, 13 October 2026, the same as the PDF: the Aarogya Virohan mark,
// then "POWERED BY AAROGYA VIROHAN . AV SUITE". The bracketed tagline was
// removed on Onkar's word. Change both together.
function PoweredBy() {
  return (
    <div className="border-t border-[#E3DCCB] pt-4 text-center">
      <p className="flex flex-wrap items-center justify-center gap-x-1.5 gap-y-0.5 text-[11px] uppercase tracking-[0.1em]">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={asset("/brand/av_mark.png")} alt="" aria-hidden="true" className="mr-0.5 h-4 w-auto" />
        <span className="whitespace-nowrap">
          <span className="font-bold text-[#5D6380]">Powered by </span>
          <span className="font-bold text-[#0B1238]">Aarogya Virohan</span>
        </span>
        <span className="text-[#1C7A54]">&bull;</span>
        <span className="whitespace-nowrap font-bold text-[#1C7A54]">AV Suite</span>
      </p>
    </div>
  )
}

export default function ReportCard({
  data
}: Props) {
  const anyUpload = [data.views.side, data.views.front, data.views.back].some(
    (v) => v?.captureSource === "upload"
  )

  return (
    <div className="relative overflow-hidden rounded-2xl border border-[#E3DCCB] bg-[#F8F4EA] shadow-[0_1px_2px_rgba(11,18,56,0.05),0_12px_32px_-16px_rgba(11,18,56,0.22)]">

      <Letterhead patient={data.patient} reportId={data.reportId} branding={data.branding} />

      {/* Watermark, 13 October 2026: the logo mark tiled over the whole
          report body, so a screenshot of any part of the report still
          carries it (one centred mark appeared only in the middle). The
          fade is baked into the PNG. Decorative, so it is a background,
          invisible to screen readers. */}
      <div
        className="relative bg-[length:320px_auto] bg-repeat px-4 py-6 sm:px-10 sm:py-8"
        style={{ backgroundImage: `url('${asset("/brand/av_watermark_tile.png")}')` }}
      >

        <div className="relative space-y-10">

          {/* RR-6: same title as the PDF. */}
          <h1 className="font-display text-[22px] font-extrabold text-[#0B1238]">Posture Screening Report</h1>

          <PatientBox patient={data.patient} reportId={data.reportId} branding={data.branding} />

          {/* RR-3: same line as SCOPE_LINE in pdf_service.py. */}
          <p className="-mt-6 text-[13px] text-[#5D6380]">
            Screening scope: photo-based screening of standing posture only. It does not measure pain, joint movement, stiffness or strength.
          </p>

          <ViewSection
            viewName="Sagittal (Side) Plane"
            data={data.views.side}
          />

          <ViewSection
            viewName="Coronal (Front) Plane"
            data={data.views.front}
          />

          <ViewSection
            viewName="Posterior (Back) Plane"
            data={data.views.back}
          />

          {data.signature && <SignaturePanel data={data.signature} />}

          <SynthesisPanel data={data.synthesis} />

          {/* Normal ranges: basis and sources, its own section above the
              disclaimer, one line per measure (17 November 2026). Same text
              as the PDF (backend reference_ranges.py). */}
          {data.screeningSources && data.screeningSources.length > 0 && (
            <div>
              <p className="text-[10.5px] font-bold uppercase tracking-[0.1em] text-[#1C7A54]">Normal ranges: basis and sources</p>
              {data.screeningNote && <p className="mt-1 text-[13px] text-[#5D6380]">{data.screeningNote}</p>}
              {data.screeningSources.map((s) => (
                <p key={s.name} className="mt-1 text-[13px] leading-relaxed text-[#141A33]">
                  <span className="font-semibold">{s.name}:</span> {s.text}
                </p>
              ))}
            </div>
          )}

          <div className="rounded-xl border border-[#E3DCCB] bg-[#FFFDF7] px-4 py-3.5">
            <p className="text-[10.5px] font-bold uppercase tracking-[0.1em] text-[#1C7A54]">Disclaimer</p>
            {/* D-044 wording (RR-2, 29 Nov 2026). Same text as DISCLAIMER in
                pdf_service.py; do not reword without the founders. */}
            <p className="mt-1.5 text-[13px] leading-relaxed text-[#141A33]">
              This screening report is generated from 2D photographs using automated landmark tracking. It records static alignment only and does not diagnose a condition, predict injury or explain pain. It must be correlated with the patient&apos;s symptoms and movement assessment by a licensed physiotherapist.
            </p>
            <p className="mt-2 text-[12px] text-[#5D6380]">Left and right refer to the patient&apos;s own sides.</p>
            {anyUpload && (
              <p className="mt-1 text-[12px] text-[#5D6380]">
                {/* Same text as UPLOAD_NOTE in pdf_service.py. */}
                Views marked &ldquo;Uploaded photo&rdquo; were measured the same way as a guided capture, but were not taken with the guided camera&rsquo;s level check. Compare them with later visits with that in mind.
              </p>
            )}
            {data.analysisVersion && (
              <p className="mt-1 text-[11px] text-[#5D6380]">
                Analysis version {data.analysisVersion}. Values and grades are only comparable with reports carrying the same version.
              </p>
            )}
          </div>

          <PoweredBy />

        </div>
      </div>
    </div>
  )
}
