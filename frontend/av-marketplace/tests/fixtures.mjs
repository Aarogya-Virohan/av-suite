// Made-up answers of the store API, in the shape of docs/marketplace/API_CONTRACT.md.
// For tests and the local fake server only. The app never imports this file.

export const tools = [
  {
    slug: 'posture',
    product_key: 'posture-tool',
    name: 'Posture Analysis',
    group: 'clinical',
    verb: 'Assess',
    summary: 'Turn a quick look into a measurement your patient can see.',
    outcomes: [
      { title: 'See it', text: 'Posture recorded the same way at every visit.' },
      { title: 'Show it', text: 'A clear report your patient understands.' },
      { title: 'Track it', text: 'Compare today with the first visit.' }
    ],
    image: { url: '/store/posture.webp', alt: '' },
    dark: false,
    state: 'live',
    seo_title: null,
    seo_description: null
  },
  {
    slug: 'exercise-library',
    product_key: 'exercise-library',
    name: 'Exercise Library',
    group: 'clinical',
    verb: 'Treat',
    summary: 'Send every patient home with a plan they can follow.',
    outcomes: [
      { title: 'Build', text: 'A home plan in a few minutes.' },
      { title: 'Send', text: 'The patient gets it on their phone.' },
      { title: 'Adjust', text: 'Change the plan as they recover.' }
    ],
    image: { url: '/store/exercise.webp', alt: '' },
    dark: true,
    state: 'live',
    seo_title: null,
    seo_description: null
  },
  {
    slug: 'psychosocial-screening',
    product_key: 'psycho-social-screening',
    name: 'Psychosocial Screening',
    group: 'clinical',
    verb: 'Understand',
    summary: 'Notice the worry or low mood that slows recovery.',
    outcomes: [
      { title: 'Ask', text: 'Patients answer on their own phone, in their language.' },
      { title: 'Notice', text: 'Know who needs a conversation today.' },
      { title: 'Follow', text: 'See how things change over the visits.' }
    ],
    image: { url: '/store/screening.webp', alt: '' },
    dark: false,
    state: 'live',
    seo_title: null,
    seo_description: null
  },
  {
    slug: 'clinical-decision-support',
    product_key: 'clinical-decision-support',
    name: 'Clinical Decision Support',
    group: 'clinical',
    verb: 'Decide',
    summary: 'Your findings, read together. You make the call.',
    outcomes: [
      { title: 'Together', text: 'Findings from your tools in one place.' },
      { title: 'Clear', text: 'See the reason behind each suggestion.' },
      { title: 'Yours', text: 'The physiotherapist always decides.' }
    ],
    image: { url: '/store/cdss.webp', alt: '' },
    dark: true,
    state: 'coming_soon',
    seo_title: null,
    seo_description: null
  },
  {
    slug: 'digital-prescription',
    product_key: null,
    name: 'Digital Prescription',
    group: 'clinical',
    verb: 'Prescribe',
    summary: 'One clear prescription from the first visit to the last.',
    outcomes: [
      { title: 'Write', text: 'Assessment, treatment and follow-up in one place.' },
      { title: 'Share', text: 'The patient leaves with something they can read.' },
      { title: 'Continue', text: 'The next visit starts where this one ended.' }
    ],
    image: { url: '/store/rx.webp', alt: '' },
    dark: true,
    state: 'coming_soon',
    seo_title: null,
    seo_description: null
  },
  {
    slug: 'crm',
    product_key: 'crm',
    name: 'CRM',
    group: 'management',
    verb: 'Manage',
    summary: 'Patients, appointments and payments, all in order.',
    outcomes: [
      { title: 'The diary', text: 'Everyone knows who is coming in.' },
      { title: 'The money', text: 'Billed, paid and pending at a glance.' },
      { title: 'The team', text: 'Each person sees only what they need.' }
    ],
    image: { url: '/store/crmw.webp', alt: '' },
    dark: false,
    state: 'live',
    seo_title: null,
    seo_description: null
  }
];

export const equipment = {
  categories: [
    { slug: 'beds', name: 'Beds' },
    { slug: 'machines', name: 'Machines' },
    { slug: 'vr', name: 'VR' },
    { slug: 'exercise', name: 'Exercise' },
    { slug: 'walking', name: 'Walking' }
  ],
  brands: [ { slug: 'bharat-physio', name: 'Bharat Physio', origin: 'indian' }, { slug: 'northline', name: 'Northline', origin: 'international' } ],
  products: [
    {
      slug: 'powered-treatment-bed',
      name: 'Powered treatment bed',
      category: 'beds',
      brand: 'bharat-physio',
      summary: null,
      image: { url: '/store/bed.webp', alt: 'Powered treatment bed' },
      price_paise: null,
      gst_rate: null,
      total_paise: null,
      currency: 'INR',
      stock_state: 'in_stock',
      can_order: false
    },
    {
      slug: 'ultrasound-therapy-unit',
      name: 'Ultrasound therapy unit',
      category: 'machines',
      brand: 'northline',
      summary: null,
      image: { url: '/store/ultra.webp', alt: 'Ultrasound therapy unit' },
      price_paise: null,
      gst_rate: null,
      total_paise: null,
      currency: 'INR',
      stock_state: 'in_stock',
      can_order: false
    },
    {
      slug: 'vr-rehab-headset',
      name: 'VR rehab headset',
      category: 'vr',
      brand: 'northline',
      summary: null,
      image: { url: '/store/vr.webp', alt: 'VR rehab headset' },
      price_paise: null,
      gst_rate: null,
      total_paise: null,
      currency: 'INR',
      stock_state: 'in_stock',
      can_order: false
    },
    {
      slug: 'resistance-bands',
      name: 'Resistance bands',
      category: 'exercise',
      brand: 'northline',
      summary: null,
      image: { url: '/store/bands.webp', alt: 'Resistance bands' },
      price_paise: null,
      gst_rate: null,
      total_paise: null,
      currency: 'INR',
      stock_state: 'in_stock',
      can_order: false
    },
    {
      slug: 'exercise-ball-and-ring',
      name: 'Exercise ball and ring',
      category: 'exercise',
      brand: 'bharat-physio',
      summary: null,
      image: { url: '/store/eball.webp', alt: 'Exercise ball and ring' },
      price_paise: null,
      gst_rate: null,
      total_paise: null,
      currency: 'INR',
      stock_state: 'in_stock',
      can_order: false
    },
    {
      slug: 'parallel-bars',
      name: 'Parallel bars',
      category: 'walking',
      brand: 'bharat-physio',
      summary: null,
      image: { url: '/store/bars.webp', alt: 'Parallel bars' },
      price_paise: null,
      gst_rate: null,
      total_paise: null,
      currency: 'INR',
      stock_state: 'in_stock',
      can_order: false
    },
    {
      slug: 'foam-roller-set',
      name: 'Foam roller set',
      category: 'exercise',
      brand: 'northline',
      summary: null,
      image: { url: '/store/roller.webp', alt: 'Foam roller set' },
      price_paise: null,
      gst_rate: null,
      total_paise: null,
      currency: 'INR',
      stock_state: 'in_stock',
      can_order: false
    },
    {
      slug: 'dumbbell-pair',
      name: 'Dumbbell pair',
      category: 'exercise',
      brand: 'bharat-physio',
      summary: null,
      image: { url: '/store/dumb.webp', alt: 'Dumbbell pair' },
      price_paise: null,
      gst_rate: null,
      total_paise: null,
      currency: 'INR',
      stock_state: 'in_stock',
      can_order: false
    }
  ]
};

export const posts = [
  {
    slug: 'knee-pain-on-stairs',
    kind: 'article',
    title: 'Knee pain on stairs: what to check first',
    summary: 'Stairs load the knee more than level walking. A few simple checks tell you where to begin.',
    topic: 'Clinical',
    reader: 'For physiotherapists',
    author_name: null,
    minutes: 4,
    image: { url: '/store/knee.webp', alt: '' },
    published_at: '2026-12-23T09:00:00+05:30',
    blocks: [
      {
        type: 'text',
        text: 'Many people first notice knee trouble on the stairs. The knee bends further and carries more load there than on flat ground, so a small problem shows up early.'
      },
      { type: 'heading', text: 'Start with the story' },
      {
        type: 'list',
        items: [
          'Is it worse going up or coming down?',
          'Is the pain at the front, the side or deep inside?',
          'Did it begin after a fall, a twist or more activity than usual?'
        ]
      },
      { type: 'heading', text: 'Watch before you test' },
      {
        type: 'text',
        text: 'Ask the patient to step down from a low step. Look at the hip, the knee and the foot together. Note what changes when you guide the movement.'
      },
      {
        type: 'note',
        title: 'Refer first',
        text: 'A hot, swollen knee, a locked knee, fever, or being unable to put weight on the leg after an injury needs medical review before exercise.'
      },
      { type: 'heading', text: 'Choose one starting point' },
      {
        type: 'text',
        text: 'Pick the movement that matters most to the patient and measure it. Repeat the same check at the next visit, so you both see the change.'
      }
    ],
    questions: [
      {
        question: 'Should the patient stop using stairs?',
        answer: 'Not always. Fewer trips, a handrail and a slower pace are often enough while strength improves.'
      },
      { question: 'When should I check again?', answer: 'Repeat the same step test at each visit, so the results can be compared.' }
    ],
    seo_title: null,
    seo_description: null
  },
  {
    slug: 'home-exercise-patients-do',
    kind: 'article',
    title: 'Home exercise your patient will actually do',
    summary: 'A short plan that gets done beats a long one that stays on paper.',
    topic: 'Clinical',
    reader: 'For physiotherapists',
    author_name: null,
    minutes: 3,
    image: { url: '/store/exercise.webp', alt: '' },
    published_at: '2026-12-22T09:00:00+05:30',
    blocks: [
      {
        type: 'text',
        text: 'Most patients leave the clinic meaning to exercise. Then the day gets busy. The plan has to fit the day they really have.'
      },
      { type: 'heading', text: 'Keep it short' },
      { type: 'text', text: 'Begin with two or three exercises. Add more only when these are easy to remember and do.' },
      { type: 'heading', text: 'Tie it to a habit' },
      { type: 'list', items: [ 'After brushing in the morning', 'While the tea is on the stove', 'Before the evening news' ] },
      {
        type: 'note',
        title: 'Ask this before they leave',
        text: '“Show me how you will do it at home.” You will see at once what needs explaining again.'
      }
    ],
    questions: [
      {
        question: 'What if the patient missed a week?',
        answer: 'Ask what got in the way, then make the plan smaller. Starting again matters more than catching up.'
      }
    ],
    seo_title: null,
    seo_description: null
  },
  {
    slug: 'choosing-a-treatment-bed',
    kind: 'article',
    title: 'Choosing a treatment bed for a small clinic',
    summary: 'Measure the room first. Then think about your back, and the patient who finds it hard to climb.',
    topic: 'Clinic management',
    reader: 'For clinic owners',
    author_name: null,
    minutes: 3,
    image: { url: '/store/bed.webp', alt: '' },
    published_at: '2026-12-21T09:00:00+05:30',
    blocks: [
      {
        type: 'text',
        text: 'A treatment bed stays with a clinic for years. The right one depends on the room, the patients and the people who work beside it all day.'
      },
      { type: 'heading', text: 'Check these before you compare models' },
      {
        type: 'list',
        items: [
          'Space to walk on both sides',
          'The lowest height, for patients who cannot climb',
          'The weight it is rated to carry',
          'Who repairs it, and how soon'
        ]
      },
      { type: 'heading', text: 'Fixed or powered' },
      {
        type: 'text',
        text: 'A fixed bed costs less and has little to repair. A powered bed changes height at the press of a button, which helps both the patient and the therapist.'
      }
    ],
    questions: [
      {
        question: 'How much space do I need around the bed?',
        answer: 'Enough for you to work from both sides and for a wheelchair to come alongside.'
      }
    ],
    seo_title: null,
    seo_description: null
  },
  {
    slug: 'newsletter-first-issue',
    kind: 'newsletter',
    title: 'What is new at Aarogya Virohan',
    summary: 'New tools, new equipment and one idea to try in your clinic this month.',
    topic: 'Newsletter',
    reader: 'First issue',
    author_name: null,
    minutes: 2,
    image: { url: '/store/journal.webp', alt: '' },
    published_at: '2026-12-20T09:00:00+05:30',
    blocks: [
      { type: 'text', text: 'Welcome to the first issue. Once a month we share what we built, what we learned and one small thing to try.' },
      { type: 'heading', text: 'In development' },
      {
        type: 'text',
        text: 'Digital Prescription and Clinical Decision Support are being built now. We will write here when they are ready for clinics.'
      },
      { type: 'heading', text: 'Try this month' },
      {
        type: 'text',
        text: 'Pick one movement for each new patient and measure it at every visit. Show them the first and the latest result side by side.'
      }
    ],
    questions: [],
    seo_title: null,
    seo_description: null
  }
];

export const siteItems = {
  websites: [
    { title: 'Aarogya Virohan', text: 'Our main website.', url: null, button_label: null },
    { title: 'Evidence Sphere', text: 'Another website from our team.', url: null, button_label: null }
  ],
  banners: []
};
