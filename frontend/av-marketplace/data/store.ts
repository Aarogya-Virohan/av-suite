// Content for the public marketplace pages.
// SAMPLE CONTENT: the shape below is what the marketplace API will return, so
// the pages do not change when the data moves to the backend.

export type ToolGroup = 'clinical' | 'management';

export interface StoreTool {
  slug: string;
  name: string;
  verb: string;
  summary: string;
  group: ToolGroup;
  image: string;
  dark?: boolean;
  comingSoon?: boolean;
  outcomes: { title: string; text: string }[];
}

export interface StoreProduct {
  slug: string;
  name: string;
  category: string;
  brand: 'Indian brands' | 'International brands';
  image: string;
}

export type PostBlock =
  | { type: 'heading'; text: string }
  | { type: 'text'; text: string }
  | { type: 'list'; items: string[] }
  | { type: 'note'; title: string; text: string }
  | { type: 'image'; image: string; alt: string };

export interface StorePost {
  slug: string;
  title: string;
  summary: string;
  topic: string;
  reader: string;
  minutes: number;
  image: string;
  blocks: PostBlock[];
  questions: { question: string; answer: string }[];
}

export interface StoreSite {
  name: string;
  text: string;
  /** Empty until the founders share the address. */
  url: string;
}

export const tools: StoreTool[] = [
  {
    slug: 'posture', name: 'Posture Analysis', verb: 'Assess', group: 'clinical', image: 'posture',
    summary: 'Turn a quick look into a measurement your patient can see.',
    outcomes: [
      { title: 'See it', text: 'Posture recorded the same way at every visit.' },
      { title: 'Show it', text: 'A clear report your patient understands.' },
      { title: 'Track it', text: 'Compare today with the first visit.' },
    ],
  },
  {
    slug: 'exercise-library', name: 'Exercise Library', verb: 'Treat', group: 'clinical', image: 'exercise', dark: true,
    summary: 'Send every patient home with a plan they can follow.',
    outcomes: [
      { title: 'Build', text: 'A home plan in a few minutes.' },
      { title: 'Send', text: 'The patient gets it on their phone.' },
      { title: 'Adjust', text: 'Change the plan as they recover.' },
    ],
  },
  {
    slug: 'psychosocial-screening', name: 'Psychosocial Screening', verb: 'Understand', group: 'clinical', image: 'screening',
    summary: 'Notice the worry or low mood that slows recovery.',
    outcomes: [
      { title: 'Ask', text: 'Patients answer on their own phone, in their language.' },
      { title: 'Notice', text: 'Know who needs a conversation today.' },
      { title: 'Follow', text: 'See how things change over the visits.' },
    ],
  },
  {
    slug: 'clinical-decision-support', name: 'Clinical Decision Support', verb: 'Decide', group: 'clinical', image: 'cdss', dark: true, comingSoon: true,
    summary: 'Your findings, read together. You make the call.',
    outcomes: [
      { title: 'Together', text: 'Findings from your tools in one place.' },
      { title: 'Clear', text: 'See the reason behind each suggestion.' },
      { title: 'Yours', text: 'The physiotherapist always decides.' },
    ],
  },
  {
    slug: 'digital-prescription', name: 'Digital Prescription', verb: 'Prescribe', group: 'clinical', image: 'rx', dark: true, comingSoon: true,
    summary: 'One clear prescription from the first visit to the last.',
    outcomes: [
      { title: 'Write', text: 'Assessment, treatment and follow-up in one place.' },
      { title: 'Share', text: 'The patient leaves with something they can read.' },
      { title: 'Continue', text: 'The next visit starts where this one ended.' },
    ],
  },
  {
    slug: 'crm', name: 'CRM', verb: 'Manage', group: 'management', image: 'crmw',
    summary: 'Patients, appointments and payments, all in order.',
    outcomes: [
      { title: 'The diary', text: 'Everyone knows who is coming in.' },
      { title: 'The money', text: 'Billed, paid and pending at a glance.' },
      { title: 'The team', text: 'Each person sees only what they need.' },
    ],
  },
];

export const equipment: StoreProduct[] = [
  { slug: 'powered-treatment-bed', name: 'Powered treatment bed', category: 'Beds', brand: 'Indian brands', image: 'bed' },
  { slug: 'ultrasound-therapy-unit', name: 'Ultrasound therapy unit', category: 'Machines', brand: 'International brands', image: 'ultra' },
  { slug: 'vr-rehab-headset', name: 'VR rehab headset', category: 'VR', brand: 'International brands', image: 'vr' },
  { slug: 'resistance-bands', name: 'Resistance bands', category: 'Exercise', brand: 'International brands', image: 'bands' },
  { slug: 'exercise-ball-and-ring', name: 'Exercise ball and ring', category: 'Exercise', brand: 'Indian brands', image: 'eball' },
  { slug: 'parallel-bars', name: 'Parallel bars', category: 'Walking', brand: 'Indian brands', image: 'bars' },
  { slug: 'foam-roller-set', name: 'Foam roller set', category: 'Exercise', brand: 'International brands', image: 'roller' },
  { slug: 'dumbbell-pair', name: 'Dumbbell pair', category: 'Exercise', brand: 'Indian brands', image: 'dumb' },
];

export const sites: StoreSite[] = [
  { name: 'Aarogya Virohan', text: 'Our main website.', url: '' },
  { name: 'Evidence Sphere', text: 'Another website from our team.', url: '' },
];

export const posts: StorePost[] = [
  {
    slug: 'knee-pain-on-stairs', title: 'Knee pain on stairs: what to check first', topic: 'Clinical', reader: 'For physiotherapists', minutes: 4, image: 'knee',
    summary: 'Stairs load the knee more than level walking. A few simple checks tell you where to begin.',
    blocks: [
      { type: 'text', text: 'Many people first notice knee trouble on the stairs. The knee bends further and carries more load there than on flat ground, so a small problem shows up early.' },
      { type: 'heading', text: 'Start with the story' },
      { type: 'list', items: ['Is it worse going up or coming down?', 'Is the pain at the front, the side or deep inside?', 'Did it begin after a fall, a twist or more activity than usual?'] },
      { type: 'heading', text: 'Watch before you test' },
      { type: 'text', text: 'Ask the patient to step down from a low step. Look at the hip, the knee and the foot together. Note what changes when you guide the movement.' },
      { type: 'note', title: 'Refer first', text: 'A hot, swollen knee, a locked knee, fever, or being unable to put weight on the leg after an injury needs medical review before exercise.' },
      { type: 'heading', text: 'Choose one starting point' },
      { type: 'text', text: 'Pick the movement that matters most to the patient and measure it. Repeat the same check at the next visit, so you both see the change.' },
    ],
    questions: [
      { question: 'Should the patient stop using stairs?', answer: 'Not always. Fewer trips, a handrail and a slower pace are often enough while strength improves.' },
      { question: 'When should I check again?', answer: 'Repeat the same step test at each visit, so the results can be compared.' },
    ],
  },
  {
    slug: 'home-exercise-patients-do', title: 'Home exercise your patient will actually do', topic: 'Clinical', reader: 'For physiotherapists', minutes: 3, image: 'exercise',
    summary: 'A short plan that gets done beats a long one that stays on paper.',
    blocks: [
      { type: 'text', text: 'Most patients leave the clinic meaning to exercise. Then the day gets busy. The plan has to fit the day they really have.' },
      { type: 'heading', text: 'Keep it short' },
      { type: 'text', text: 'Begin with two or three exercises. Add more only when these are easy to remember and do.' },
      { type: 'heading', text: 'Tie it to a habit' },
      { type: 'list', items: ['After brushing in the morning', 'While the tea is on the stove', 'Before the evening news'] },
      { type: 'note', title: 'Ask this before they leave', text: '“Show me how you will do it at home.” You will see at once what needs explaining again.' },
    ],
    questions: [{ question: 'What if the patient missed a week?', answer: 'Ask what got in the way, then make the plan smaller. Starting again matters more than catching up.' }],
  },
  {
    slug: 'choosing-a-treatment-bed', title: 'Choosing a treatment bed for a small clinic', topic: 'Clinic management', reader: 'For clinic owners', minutes: 3, image: 'bed',
    summary: 'Measure the room first. Then think about your back, and the patient who finds it hard to climb.',
    blocks: [
      { type: 'text', text: 'A treatment bed stays with a clinic for years. The right one depends on the room, the patients and the people who work beside it all day.' },
      { type: 'heading', text: 'Check these before you compare models' },
      { type: 'list', items: ['Space to walk on both sides', 'The lowest height, for patients who cannot climb', 'The weight it is rated to carry', 'Who repairs it, and how soon'] },
      { type: 'heading', text: 'Fixed or powered' },
      { type: 'text', text: 'A fixed bed costs less and has little to repair. A powered bed changes height at the press of a button, which helps both the patient and the therapist.' },
    ],
    questions: [{ question: 'How much space do I need around the bed?', answer: 'Enough for you to work from both sides and for a wheelchair to come alongside.' }],
  },
  {
    slug: 'newsletter-first-issue', title: 'What is new at Aarogya Virohan', topic: 'Newsletter', reader: 'First issue', minutes: 2, image: 'journal',
    summary: 'New tools, new equipment and one idea to try in your clinic this month.',
    blocks: [
      { type: 'text', text: 'Welcome to the first issue. Once a month we share what we built, what we learned and one small thing to try.' },
      { type: 'heading', text: 'In development' },
      { type: 'text', text: 'Digital Prescription and Clinical Decision Support are being built now. We will write here when they are ready for clinics.' },
      { type: 'heading', text: 'Try this month' },
      { type: 'text', text: 'Pick one movement for each new patient and measure it at every visit. Show them the first and the latest result side by side.' },
    ],
    questions: [],
  },
];

export const findTool = (slug: string) => tools.find((tool) => tool.slug === slug);
export const findPost = (slug: string) => posts.find((post) => post.slug === slug);
export const image = (name: string) => `/store/${name}.webp`;
