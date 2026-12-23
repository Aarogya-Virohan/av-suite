# Marketplace API contract (MKT-a, roadmap 1.12)

Both routers serve exactly these paths, permissions and models.

- All paths are under `/api/v1`.
- Every answer is wrapped in `ResponseEnvelope` (`{data, meta}`).
- Public models: `backend/app/schemas/marketplace_store.py`.
  Platform models: `backend/app/schemas/platform_store.py`.
- All names are snake_case. Money is an integer in paise. `gst_rate` is sent as
  a number in answers. Times are ISO 8601 with an offset.
- Text is plain text only, never HTML. Show it as text; never render it as HTML.

## Image paths

An image path starting with `/store/` is a picture bundled with the website and
is returned unchanged. Any other path belongs to the public bucket
`marketplace`.

So a `url` in an answer is either absolute (`https://...`) or starts with
`/store/`. A path never contains `..`, `\`, `:`, `%`, `?` or `#`.

## Public: `/marketplace/public/store`

No login. The GET limit is high because the website server calls for all
visitors from few addresses. Every window must stay at 15 minutes or less: the
limiter deletes rows older than that (`PRUNE_AFTER` in
`services/platform_rate_limit.py`).

| Method | Path | Limit | Request | Response |
|---|---|---|---|---|
| GET | /tools | 600 per 5 min per IP | none | list[StoreToolOut] |
| GET | /equipment | 600 per 5 min per IP | none | StoreEquipmentOut |
| GET | /equipment/{slug} | 600 per 5 min per IP | none | StoreProductDetailOut |
| GET | /posts?kind= | 600 per 5 min per IP | query `kind`: article or newsletter (optional) | list[StorePostOut] |
| GET | /posts/{slug} | 600 per 5 min per IP | none | StorePostDetailOut |
| GET | /site-items | 600 per 5 min per IP | none | StoreSiteItemsOut |
| POST | /newsletter | 10 per 15 min per IP and 5 per 15 min per email | NewsletterSignupIn | data: null |
| POST | /newsletter/unsubscribe | 20 per 15 min per IP | NewsletterUnsubscribeIn | data: null |

What the public sees:

- Tools: state `live` or `coming_soon`; never `hidden`.
- Equipment: published products of an active category only. An inactive brand is
  left out, and its products then have `brand` null.
- Posts: status `published` only, newest `published_at` first.
- Site items: active, and inside `starts_at` / `ends_at` when set.
- The two newsletter calls answer the same way whether or not the email or
  token is known. A signup stores the email in lower case.
- `can_order` is false until ordering exists.
- An unknown, hidden or unpublished slug answers 404.
- Every successful GET answers with `Cache-Control: public, max-age=300`, so a change can
  take five minutes to show. Each path has its own counter; over the limit the
  answer is 429 with `Retry-After`.

## Platform: `/platform/store`

Control Center operator token. `read` = `platform.store.read` (owner and
support). `manage` = `platform.store.manage` (owner only).

| Method | Path | Permission | Request | Response |
|---|---|---|---|---|
| GET | /tools | read | none | list[StoreToolAdminOut] |
| PATCH | /tools/{id} | manage | StoreToolUpdate | StoreToolAdminOut |
| GET | /categories | read | none | list[StoreCategoryAdminOut] |
| POST | /categories | manage | StoreCategoryCreate | StoreCategoryAdminOut |
| PATCH | /categories/{id} | manage | StoreCategoryUpdate | StoreCategoryAdminOut |
| GET | /brands | read | none | list[StoreBrandAdminOut] |
| POST | /brands | manage | StoreBrandCreate | StoreBrandAdminOut |
| PATCH | /brands/{id} | manage | StoreBrandUpdate | StoreBrandAdminOut |
| GET | /products?page=&page_size= | read | none | list[StoreProductAdminOut], meta: MetaPagination |
| POST | /products | manage | StoreProductCreate | StoreProductAdminOut |
| GET | /products/{id} | read | none | StoreProductAdminOut |
| PATCH | /products/{id} | manage | StoreProductUpdate | StoreProductAdminOut |
| GET | /posts?page=&page_size= | read | none | list[ContentPostAdminOut], meta: MetaPagination |
| POST | /posts | manage | ContentPostCreate | ContentPostAdminOut |
| GET | /posts/{id} | read | none | ContentPostAdminOut |
| PATCH | /posts/{id} | manage | ContentPostUpdate | ContentPostAdminOut |
| DELETE | /posts/{id} | manage | none (draft only) | data: null |
| GET | /site-items | read | none | list[StoreSiteItemAdminOut] |
| POST | /site-items | manage | StoreSiteItemCreate | StoreSiteItemAdminOut |
| PATCH | /site-items/{id} | manage | StoreSiteItemUpdate | StoreSiteItemAdminOut |
| DELETE | /site-items/{id} | manage | none | data: null |
| POST | /images | manage | multipart, field `file` | ImageUploadOut |
| GET | /newsletter | read | none | NewsletterCountOut |

Paging: `page` from 1 (default 1), `page_size` 1 to 100 (default 20).

## Rules for writes

- Writes send image paths (`image_path`, `cover_image_path`, `images[].path`,
  image block `path`). Answers carry the path and the url.
- Image block: write `{type, path, alt}`, public answer `{type, url, alt}`,
  platform answer `{type, path, url, alt}`.
- Block types: `heading {text}`, `text {text}`, `list {items}`,
  `note {title, text}`, `image`, `link {text, url}`.
- Update models are partial and refuse unknown fields. A field left out stays
  as it is. `null` is accepted only where the value can be empty.
- `price_paise`, `gst_rate` and `total_paise` are sent together: all set or all
  null. `price_paise` is before GST; `total_paise` is what the buyer pays.
- `published_at` and `created_by_operator_id` are set by the server.
  `published_at` is set when a post is first published.
- `read_minutes` is always computed by the server from the blocks and questions
  (200 words per minute, rounded up, at least 1). A sent value is ignored.
- A published post cannot be deleted (409). Unpublish it first; `published_at`
  keeps the time of the first publish.
- Pictures (`POST /images`): JPG, PNG or WebP, at most 10 MB and 50 megapixels.
  They are stored as WebP with a long side of at most 2000 px.
- Limits: slug `^[a-z0-9]+(-[a-z0-9]+)*$`, 100 blocks, text 5000 characters,
  50 items in a list. Every url is `http://` or `https://`.

## Checked against the stored row

The models see only what was sent:

- `state` = `live` needs a `product_key` that exists in `products`, and never
  `exercise-prescription` or `clinical-decision-support` (422).
- Two tools cannot use the same `product_key` (409).
- `ends_at` after `starts_at` when only one of them is sent.
- A repeated slug answers 409 "Slug already in use". A category or brand id that
  does not exist answers 422.
