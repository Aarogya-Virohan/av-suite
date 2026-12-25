// A small stand-in for the store API, for local work and screenshots only.
//
//   node tests/fake-api.mjs                      store content on :9005
//   PROXY_TO=http://localhost:8000 node ...      every other path goes to a real local backend
//   FAKE_PAY=1 / FAKE_BANNER=1 / FAKE_EMPTY=1    tool prices and paying / one banner / empty lists
//   With FAKE_PAY=1: sign in as admin@example.com or staff@example.com with any password.
//   POST /__fake {"state": {...}} changes the state of tests/fake-pay.mjs, {"next": [route, status, code, details]}
//   sets the next answer of a route, and GET /__fake lists the calls so far.
import { createServer } from 'node:http';
import { createFakePay, refusal } from './fake-pay.mjs';
import { equipment, posts, siteItems, tools } from './fixtures.mjs';

const { PORT = '9005', PROXY_TO, FAKE_PAY, FAKE_BANNER, FAKE_EMPTY } = process.env;
const STORE = '/api/v1/marketplace/public/store';
const banner = { title: 'New in the store.', text: 'Parallel bars for walking practice are here.', url: 'https://example.com/news', button_label: 'See more' };
const pay = FAKE_PAY ? createFakePay() : null;

const summary = ({ blocks, questions, seo_title, seo_description, ...post }) => post;

function answer(method, path) {
  if (method === 'POST' && path === `${STORE}/newsletter`) return null;
  if (method !== 'GET') return undefined;
  switch (path) {
    case `${STORE}/tools`: return FAKE_EMPTY ? [] : tools;
    case `${STORE}/equipment`: return FAKE_EMPTY ? { categories: [], brands: [], products: [] } : equipment;
    case `${STORE}/posts`: return FAKE_EMPTY ? [] : posts.map(summary);
    case `${STORE}/site-items`: return FAKE_EMPTY ? { websites: [], banners: [] } : { ...siteItems, banners: FAKE_BANNER ? [banner] : [] };
  }
  return path.startsWith(`${STORE}/posts/`) ? posts.find((post) => path === `${STORE}/posts/${post.slug}`) : undefined;
}

createServer(async (request, response) => {
  const path = request.url.split('?')[0];
  const cors = { 'Access-Control-Allow-Origin': request.headers.origin ?? '*', 'Access-Control-Allow-Headers': 'content-type,accept' };
  if (request.method === 'OPTIONS') { response.writeHead(204, cors).end(); return; }
  const send = (status, body) => response.writeHead(status, { 'Content-Type': 'application/json', ...cors }).end(body);
  const words = [];
  for await (const part of request) words.push(part);
  let body;
  try { body = JSON.parse(Buffer.concat(words).toString()); } catch { /* no body */ }
  if (pay && path === '/__fake') {
    if (body?.state) Object.assign(pay.state, body.state);
    if (body?.next) pay.next(body.next[0], refusal(...body.next.slice(1)));
    send(200, JSON.stringify(pay.calls));
    return;
  }
  const paid = pay?.answer(request.method, path, body, (request.headers.authorization ?? '').replace('Bearer ', ''));
  if (paid?.pdf) { response.writeHead(200, { 'Content-Type': 'application/pdf', 'Content-Disposition': 'attachment; filename="AV-0001.pdf"' }).end(paid.pdf); return; }
  if (paid) { send(paid.status, JSON.stringify(paid.body)); return; }
  const data = answer(request.method, path);
  if (data !== undefined) { send(200, JSON.stringify({ data, meta: {} })); return; }
  if (!PROXY_TO || path.startsWith(STORE) || request.method !== 'GET') { send(404, '{"detail":"Not Found"}'); return; }
  try {
    const real = await fetch(PROXY_TO + request.url, { headers: { authorization: request.headers.authorization ?? '' } });
    send(real.status, await real.text());
  } catch { send(503, '{"detail":"Not available"}'); }
}).listen(Number(PORT), () => console.log(`fake store API on :${PORT}`));
