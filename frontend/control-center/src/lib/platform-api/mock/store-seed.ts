import type { ContentPost, StoreBrand, StoreCategory, StoreProduct, StoreSiteItem, StoreTool } from '../types';
import { mockId } from './seed';

/** Fictional marketplace rows for the mock. The marker proves none of it reaches an http build. */
export const STORE_SEED_MARKER = 'mock-store-seed';

export interface MockStoreState {
  marker: string;
  tools: StoreTool[];
  categories: StoreCategory[];
  brands: StoreBrand[];
  products: StoreProduct[];
  posts: ContentPost[];
  siteItems: StoreSiteItem[];
  newsletter: { total: number; active: number };
}

const DAY = 24 * 60 * 60 * 1000;
const picture = (file: string) => ({ path: `/store/${file}`, url: `/store/${file}` });

export function buildStoreSeed(now: Date): MockStoreState {
  const at = (days: number) => new Date(now.getTime() + days * DAY).toISOString();
  const row = (label: string, days: number) => ({ id: mockId(`${STORE_SEED_MARKER}:${label}`), created_at: at(-days), updated_at: at(-days) });

  const tool = (i: number, slug: string, name: string, product: string | null, state: StoreTool['state'], file: string, verb: string, summary: string): StoreTool => ({
    ...row(`tool:${slug}`, 30),
    slug,
    product_key: product,
    name,
    tool_group: slug === 'crm' ? 'management' : 'clinical',
    verb,
    summary,
    outcomes: [
      { title: 'Clear for the patient', text: 'Results in simple words that a patient can take home.' },
      { title: 'Quick for the clinic', text: 'Fits inside a normal visit.' },
    ],
    image_path: `/store/${file}`,
    image_url: `/store/${file}`,
    is_dark: i % 2 === 1,
    state,
    sort_order: (i + 1) * 10,
    seo_title: null,
    seo_description: null,
  });

  const categories = ['Exercise bands', 'Balance', 'Electrotherapy', 'Treatment tables'].map((name, i) => {
    const slug = name.toLowerCase().replace(/ /g, '-');
    return { ...row(`category:${slug}`, 25), name, slug, sort_order: (i + 1) * 10, is_active: i !== 3 };
  });
  const brands = (
    [
      ['Example Physio Supplies', 'example-physio-supplies', 'IN'],
      ['Sample Rehab', 'sample-rehab', 'DE'],
      ['Demo Care', 'demo-care', null],
    ] as const
  ).map(([name, slug, country], i) => ({ ...row(`brand:${slug}`, 25), name, slug, country_code: country, sort_order: (i + 1) * 10, is_active: true }));

  const names: [string, number, string, number | null][] = [
    ['Resistance band set', 0, 'bands.webp', 79_900],
    ['Foam roller', 1, 'roller.webp', 129_900],
    ['Exercise ball', 1, 'eball.webp', 94_950],
    ['Ultrasound unit', 2, 'ultra.webp', null],
    ['Treatment table', 3, 'bed.webp', 2_450_000],
    ['Dumbbell pair', 0, 'dumb.webp', 149_900],
  ];
  const products: StoreProduct[] = Array.from({ length: 28 }, (_, i) => {
    const [base, category, file, price] = names[i % names.length];
    const size = Math.floor(i / names.length);
    const name = size === 0 ? base : `${base}, size ${size + 1}`;
    const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, '-');
    const gst = price === null ? null : i % 2 === 0 ? 12 : 18;
    return {
      ...row(`product:${slug}`, 20 - (i % 20)),
      slug,
      name,
      category_id: categories[category].id,
      brand_id: i % 4 === 3 ? null : brands[i % 3].id,
      summary: 'For daily use in a clinic and at home.',
      description: 'A sturdy piece of equipment for guided exercise. Easy to clean.',
      price_paise: price,
      gst_rate: gst,
      total_paise: price === null || gst === null ? null : Math.floor((price * (100 + gst) + 50) / 100),
      currency: 'INR',
      hsn_code: '9506',
      images: [{ ...picture(file), alt: base }],
      specs: [{ label: 'Material', value: 'Natural latex' }],
      stock_state: (['in_stock', 'made_to_order', 'out_of_stock'] as const)[i % 3],
      is_published: i % 5 !== 4,
      sort_order: (i + 1) * 10,
      seo_title: null,
      seo_description: null,
    };
  });

  const post = (slug: string, title: string, kind: ContentPost['kind'], published: boolean, days: number): ContentPost => ({
    ...row(`post:${slug}`, days),
    kind,
    slug,
    title,
    summary: 'Small changes at the desk that help the neck and shoulders through a long working day.',
    topic: 'Everyday care',
    reader: 'Patients',
    author_name: 'AV Suite team',
    read_minutes: 3,
    cover_image_path: '/store/journal.webp',
    cover_image_url: '/store/journal.webp',
    cover_alt: 'A notebook and a pen on a desk',
    blocks: [
      { type: 'heading', text: 'Start with the screen' },
      { type: 'text', text: 'Keep the top of the screen near eye level. Sit back so that the chair supports you.' },
      { type: 'list', items: ['Feet flat on the floor', 'Elbows close to the body', 'Stand up every half hour'] },
      { type: 'heading', text: 'Move a little, often' },
      { type: 'note', title: 'Good to know', text: 'If pain stays for more than a few days, speak to your physiotherapist.' },
      { type: 'image', ...picture('posture.webp'), alt: 'Side view of a relaxed sitting posture' },
      { type: 'link', text: 'See the exercise library', url: 'https://example.com/exercises' },
    ],
    questions: [{ question: 'How often should I take a break?', answer: 'A short break every 30 minutes works well for most people.' }],
    seo_title: null,
    seo_description: null,
    status: published ? 'published' : 'draft',
    published_at: published ? at(-days) : null,
    created_by_operator_id: null,
  });

  const item = (title: string, kind: StoreSiteItem['kind'], i: number, active: boolean): StoreSiteItem => ({
    ...row(`site:${title}`, 10),
    kind,
    title,
    text: kind === 'banner' ? 'For clinics that join this month.' : 'Our work outside AV Suite.',
    url: 'https://example.com/',
    button_label: kind === 'banner' ? 'See the offer' : null,
    starts_at: kind === 'banner' ? '2026-12-25T00:00:00+05:30' : null,
    ends_at: kind === 'banner' ? '2027-01-10T23:59:00+05:30' : null,
    is_active: active,
    sort_order: (i + 1) * 10,
  });

  return {
    marker: STORE_SEED_MARKER,
    tools: [
      tool(0, 'crm', 'CRM', 'crm', 'live', 'crmw.webp', 'Run', 'Appointments, billing and patient records in one place.'),
      tool(1, 'posture', 'Posture', 'posture-tool', 'live', 'posture.webp', 'See', 'Three photos and a clear posture report.'),
      tool(2, 'exercise-library', 'Exercise Library', 'exercise-library', 'live', 'exercise.webp', 'Prescribe', 'Exercises with pictures, ready to share.'),
      tool(3, 'screening', 'Screening', 'psycho-social-screening', 'coming_soon', 'screening.webp', 'Listen', 'Short questionnaires that patients fill on their phone.'),
      tool(4, 'vr-rehab', 'VR Rehab', null, 'hidden', 'vr.webp', 'Move', 'Guided movement in a headset.'),
    ],
    categories,
    brands,
    products,
    posts: [
      post('desk-habits-for-a-calm-neck', 'Desk habits for a calm neck', 'article', true, 3),
      post('first-visit-what-to-expect', 'Your first visit: what to expect', 'article', false, 1),
      post('december-news', 'December news from AV Suite', 'newsletter', true, 8),
    ],
    siteItems: [item('Evidence Sphere', 'website', 0, true), item('New year offer', 'banner', 1, true), item('Partner site', 'website', 2, false)],
    newsletter: { total: 148, active: 131 },
  };
}
