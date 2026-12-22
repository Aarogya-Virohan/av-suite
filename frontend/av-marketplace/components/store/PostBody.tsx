import type { PostBlock } from '../../lib/store-types';

function Block({ block }: { block: PostBlock }) {
  switch (block.type) {
    case 'heading': return <h2>{block.text}</h2>;
    case 'text': return <p>{block.text}</p>;
    case 'list': return <ul>{block.items.map((item, index) => <li key={index}>{item}</li>)}</ul>;
    case 'note': return <aside><b>{block.title}</b><p>{block.text}</p></aside>;
    case 'image': return <img src={block.image.url} alt={block.image.alt} />;
    case 'link': return <p><a href={block.url} rel="noopener noreferrer">{block.text}</a></p>;
  }
}

/** Article content, always as text and never as HTML. */
export function PostBody({ blocks }: { blocks: PostBlock[] }) {
  return <>{blocks.map((block, index) => <Block key={index} block={block} />)}</>;
}
