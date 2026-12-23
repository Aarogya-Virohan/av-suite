import type { StoreImage } from '../../lib/store-types';

/** A content picture. Without one the space simply stays empty. */
export function Picture({ image, alt = '', ...rest }: { image: StoreImage | null; alt?: string; className?: string; loading?: 'lazy' }) {
  return image ? <img src={image.url} alt={alt} {...rest} /> : null;
}

/** One calm line where a list is missing (null) or has nothing in it. */
export function Quiet({ list }: { list: unknown[] | null }) {
  if (list?.length) return null;
  return <p className="none">{list ? 'Nothing to show here yet.' : 'We could not load this right now. Please try again in a few minutes.'}</p>;
}
