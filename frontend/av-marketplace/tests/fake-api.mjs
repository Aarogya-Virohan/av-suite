// A small stand-in for the store API, for local work and screenshots only.
//
//   node tests/fake-api.mjs                      store content on :9005
//   PROXY_TO=http://localhost:8000 node ...      every other path goes to a real local backend
//   FAKE_PLANS=1 / FAKE_BANNER=1 / FAKE_EMPTY=1  one tool price / one banner / empty lists
import { createServer } from 'node:http';
import { equipment, posts, siteItems, tools } from './fixtures.mjs';

const { PORT = '9005', PROXY_TO, FAKE_PLANS, FAKE_BANNER, FAKE_EMPTY } = process.env;
const STORE = '/api/v1/marketplace/public/store';
const banner = { title: 'New in the store.', text: 'Parallel bars for walking practice are here.', url: 'https://example.com/news', button_label: 'See more' };
const plan = { id: '1', slug: 'posture', name: 'Posture', billing_period: 'monthly', billing_interval: 1, price_paise: 100000, gst_rate: 18, total_paise: 118000, currency: 'INR', tools: [{ id: 'posture-tool', name: 'Posture Analysis' }] };

const summary = ({ blocks, questions, seo_title, seo_description, ...post }) => post;

function answer(method, path) {
  if (method === 'POST' && path === `${STORE}/newsletter`) return null;
  if (method !== 'GET') return undefined;
  switch (path) {
    case `${STORE}/tools`: return FAKE_EMPTY ? [] : tools;
    case `${STORE}/equipment`: return FAKE_EMPTY ? { categories: [], brands: [], products: [] } : equipment;
    case `${STORE}/posts`: return FAKE_EMPTY ? [] : posts.map(summary);
    case `${STORE}/site-items`: return FAKE_EMPTY ? { websites: [], banners: [] } : { ...siteItems, banners: FAKE_BANNER ? [banner] : [] };
    case '/api/v1/subscriptions/public/plans': return FAKE_PLANS ? [plan] : undefined;
  }
  return path.startsWith(`${STORE}/posts/`) ? posts.find((post) => path === `${STORE}/posts/${post.slug}`) : undefined;
}

createServer(async (request, response) => {
  const path = request.url.split('?')[0];
  const cors = { 'Access-Control-Allow-Origin': request.headers.origin ?? '*', 'Access-Control-Allow-Headers': 'content-type,accept' };
  if (request.method === 'OPTIONS') { response.writeHead(204, cors).end(); return; }
  const send = (status, body) => response.writeHead(status, { 'Content-Type': 'application/json', ...cors }).end(body);
  const data = answer(request.method, path);
  if (data !== undefined) { send(200, JSON.stringify({ data, meta: {} })); return; }
  if (!PROXY_TO || path.startsWith(STORE) || request.method !== 'GET') { send(404, '{"detail":"Not Found"}'); return; }
  try {
    const real = await fetch(PROXY_TO + request.url, { headers: { authorization: request.headers.authorization ?? '' } });
    send(real.status, await real.text());
  } catch { send(503, '{"detail":"Not available"}'); }
}).listen(Number(PORT), () => console.log(`fake store API on :${PORT}`));
