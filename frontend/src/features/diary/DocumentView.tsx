import type { ReactNode } from 'react'

import { mediaApi, type BlockNode, type Doc, type Mark } from '../../api/diary'
import { cn } from '../../lib/cn'

function Inline({ nodes }: { nodes: BlockNode[] }) {
  return (
    <>
      {nodes.map((node, index) => {
        if (node.type === 'hardBreak') return <br key={index} />
        if (node.type !== 'text' || typeof node.text !== 'string') return null
        return (
          <span key={index}>
            {applyMarks(node.text, node.marks ?? [])}
          </span>
        )
      })}
    </>
  )
}

function applyMarks(text: string, marks: Mark[]): ReactNode {
  return marks.reduce<ReactNode>((wrapped, mark) => {
    switch (mark.type) {
      case 'bold':
        return <strong>{wrapped}</strong>
      case 'italic':
        return <em>{wrapped}</em>
      case 'underline':
        return <u>{wrapped}</u>
      case 'strike':
        return <s>{wrapped}</s>
      case 'code':
        return (
          <code className="rounded-xs bg-sunk px-1 py-0.5 font-mono text-[0.9em]">{wrapped}</code>
        )
      case 'highlight':
        return <mark className="bg-ochre-soft text-ink">{wrapped}</mark>
      case 'link': {
        const href = mark.attrs?.href
        if (!href) return wrapped
        return (
          <a
            href={href}
            target="_blank"
            rel="noreferrer noopener"
            className="text-ochre-text underline decoration-ochre/40 underline-offset-4 hover:decoration-ochre"
          >
            {wrapped}
          </a>
        )
      }
      default:
        return wrapped
    }
  }, text)
}

function ImageFigure({ node }: { node: BlockNode }) {
  const attrs = node.attrs ?? {}
  const assetId = typeof attrs.assetId === 'string' ? attrs.assetId : null
  if (!assetId) return null
  const width = typeof attrs.widthPct === 'number' ? attrs.widthPct : 100
  const align = attrs.align === 'left' || attrs.align === 'full' ? attrs.align : 'center'
  const caption = typeof attrs.caption === 'string' ? attrs.caption : ''
  const description = typeof attrs.description === 'string' ? attrs.description : ''

  return (
    <figure
      className={cn(
        'my-9',
        align === 'left' && 'mr-auto',
        align === 'center' && 'mx-auto',
        align === 'full' && 'mx-auto lg:-mx-16 xl:-mx-24',
      )}
      style={{ width: align === 'full' ? undefined : `${width}%` }}
    >
      <img
        src={mediaApi.src(assetId)}
        alt={description || caption || 'A photograph from this entry'}
        loading="lazy"
        className="block w-full border border-rule bg-sunk object-cover"
      />
      {caption ? (
        <figcaption className="mt-2.5 flex gap-3 border-t border-rule pt-2 text-[12px] leading-relaxed text-muted">
          <span aria-hidden="true" className="font-mono text-[10px] uppercase tracking-[0.12em]">
            Fig.
          </span>
          <span className="max-w-[54ch]">{caption}</span>
        </figcaption>
      ) : null}
    </figure>
  )
}

function Block({ node }: { node: BlockNode }) {
  const children = node.content ?? []
  switch (node.type) {
    case 'paragraph':
      return (
        <p className="my-5 text-[17px] leading-[1.75] text-ink-soft md:text-[18px]">
          <Inline nodes={children} />
        </p>
      )
    case 'heading': {
      const level = node.attrs?.level === 2 || node.attrs?.level === 3 ? node.attrs.level : 1
      if (level === 1) {
        return (
          <h2 className="mt-12 mb-4 font-serif text-[30px] leading-tight text-ink md:text-[34px]">
            <Inline nodes={children} />
          </h2>
        )
      }
      if (level === 2) {
        return (
          <h3 className="mt-10 mb-3 font-serif text-[24px] leading-snug text-ink">
            <Inline nodes={children} />
          </h3>
        )
      }
      return (
        <h4 className="mt-8 mb-2 font-serif text-[20px] leading-snug text-ink">
          <Inline nodes={children} />
        </h4>
      )
    }
    case 'bulletList':
      return (
        <ul className="my-5 list-disc space-y-2 pl-6 text-[17px] leading-relaxed text-ink-soft marker:text-ochre md:text-[18px]">
          {children.map((item, index) => (
            <li key={index}>
              {(item.content ?? []).map((child, childIndex) => (
                <Block key={childIndex} node={child} />
              ))}
            </li>
          ))}
        </ul>
      )
    case 'orderedList':
      return (
        <ol className="my-5 list-decimal space-y-2 pl-6 text-[17px] leading-relaxed text-ink-soft marker:font-mono marker:text-[13px] marker:text-muted md:text-[18px]">
          {children.map((item, index) => (
            <li key={index}>
              {(item.content ?? []).map((child, childIndex) => (
                <Block key={childIndex} node={child} />
              ))}
            </li>
          ))}
        </ol>
      )
    case 'blockquote':
      return (
        <blockquote className="my-8 border-l-2 border-ochre pl-6 font-serif text-[21px] leading-relaxed text-ink md:text-[23px]">
          {children.map((child, index) => (
            <Block key={index} node={child} />
          ))}
        </blockquote>
      )
    case 'codeBlock':
      return (
        <pre className="my-7 overflow-x-auto border border-rule bg-surface p-4 font-mono text-[13px] leading-relaxed text-ink-soft">
          <code>{children.map((child) => child.text ?? '').join('')}</code>
        </pre>
      )
    case 'horizontalRule':
      return <hr className="my-10 border-0 border-t border-rule-strong" />
    case 'imageBlock':
      return <ImageFigure node={node} />
    default:
      return null
  }
}

export function DocumentView({ document }: { document: Doc }) {
  return (
    <div className="diary-reading">
      {document.content.map((node, index) => (
        <Block key={index} node={node} />
      ))}
    </div>
  )
}
