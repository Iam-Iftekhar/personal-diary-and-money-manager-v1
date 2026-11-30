import { mergeAttributes, Node } from '@tiptap/core'
import type { Editor } from '@tiptap/core'
import {
  NodeViewWrapper,
  ReactNodeViewRenderer,
  type NodeViewProps,
} from '@tiptap/react'
import { AlignCenter, AlignLeft, GripVertical, Maximize2, Trash2 } from 'lucide-react'
import { useState } from 'react'
import type { PointerEvent as ReactPointerEvent, ReactNode } from 'react'

import { mediaApi } from '../../../api/diary'
import { cn } from '../../../lib/cn'

type Align = 'left' | 'center' | 'full'

type ImageAttrs = {
  assetId: string | null
  widthPct: number
  align: Align
  caption: string
  description: string
}

function topLevelBoundaries(editor: Editor): number[] {
  const found: number[] = []
  editor.state.doc.forEach((_node, offset) => found.push(offset))
  found.push(editor.state.doc.content.size)
  return found
}

function nearestBoundary(editor: Editor, target: number, ownPos: number): number | null {
  const own = editor.state.doc.nodeAt(ownPos)
  const ownEnd = own ? ownPos + own.nodeSize : ownPos
  const candidates = topLevelBoundaries(editor).filter(
    (boundary) => boundary < ownPos || boundary > ownEnd,
  )
  if (!candidates.length) return null
  return candidates.reduce((best, boundary) =>
    Math.abs(boundary - target) < Math.abs(best - target) ? boundary : best,
  )
}

function moveBlock(editor: Editor, ownPos: number, target: number): void {
  const node = editor.state.doc.nodeAt(ownPos)
  if (!node) return
  const boundary = nearestBoundary(editor, target, ownPos)
  if (boundary === null) return
  const insertAt = boundary > ownPos + node.nodeSize ? boundary - node.nodeSize : boundary
  if (insertAt === ownPos) return
  const transaction = editor.state.tr
    .delete(ownPos, ownPos + node.nodeSize)
    .insert(insertAt, node)
  editor.view.dispatch(transaction)
}

function shiftBlock(editor: Editor, ownPos: number, direction: -1 | 1): void {
  const boundaries = topLevelBoundaries(editor)
  const index = boundaries.indexOf(ownPos)
  const target = boundaries[index + direction]
  if (target === undefined) return
  moveBlock(editor, ownPos, target)
}

function AlignButton({
  active,
  label,
  onClick,
  children,
}: {
  active: boolean
  label: string
  onClick: () => void
  children: ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      aria-pressed={active}
      title={label}
      className={cn(
        'flex h-7 w-7 items-center justify-center transition-colors',
        active ? 'bg-ink text-paper' : 'text-muted hover:bg-sunk hover:text-ink',
      )}
    >
      {children}
    </button>
  )
}

function ImageBlockView({ node, updateAttributes, deleteNode, selected, editor, getPos }: NodeViewProps) {
  const attrs = node.attrs as ImageAttrs
  const [dragging, setDragging] = useState(false)
  const [indicatorY, setIndicatorY] = useState<number | null>(null)

  const src = attrs.assetId ? mediaApi.src(attrs.assetId) : ''

  function beginDrag(event: ReactPointerEvent<HTMLButtonElement>) {
    if (event.button !== 0) return
    const ownPos = typeof getPos === 'function' ? getPos() : undefined
    if (typeof ownPos !== 'number') return
    event.preventDefault()
    setDragging(true)

    const onMove = (move: PointerEvent) => {
      const at = editor.view.posAtCoords({ left: move.clientX, top: move.clientY })
      if (!at) {
        setIndicatorY(null)
        return
      }
      const boundary = nearestBoundary(editor, at.pos, ownPos)
      setIndicatorY(boundary === null ? null : move.clientY)
    }

    const finish = () => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
      window.removeEventListener('pointercancel', finish)
      setDragging(false)
      setIndicatorY(null)
    }

    const onUp = (up: PointerEvent) => {
      const at = editor.view.posAtCoords({ left: up.clientX, top: up.clientY })
      finish()
      if (at) moveBlock(editor, ownPos, at.pos)
    }

    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
    window.addEventListener('pointercancel', finish)
  }

  function align(next: Align) {
    updateAttributes({ align: next })
  }

  return (
    <NodeViewWrapper
      as="figure"
      className={cn(
        'group my-0 w-full py-4',
        dragging && 'opacity-60',
        selected && 'outline outline-1 outline-offset-4 outline-ochre/50',
      )}
      data-image-block=""
    >
      {indicatorY !== null ? (
        <div
          aria-hidden="true"
          style={{ top: indicatorY }}
          className="pointer-events-none fixed inset-x-[280px] z-50 h-0.5 bg-ochre"
        />
      ) : null}

      <div className="flex items-start gap-2">
        <button
          type="button"
          onPointerDown={beginDrag}
          onKeyDown={(event) => {
            const ownPos = typeof getPos === 'function' ? getPos() : undefined
            if (typeof ownPos !== 'number') return
            if (event.key === 'ArrowUp') {
              event.preventDefault()
              shiftBlock(editor, ownPos, -1)
            }
            if (event.key === 'ArrowDown') {
              event.preventDefault()
              shiftBlock(editor, ownPos, 1)
            }
          }}
          aria-label="Move image between blocks"
          title="Drag to move, or use the arrow keys"
          className="mt-1 flex h-7 w-9 shrink-0 cursor-grab touch-none items-center justify-center border border-rule bg-surface text-muted opacity-60 transition-colors hover:border-ink hover:text-ink group-hover:opacity-100 focus-visible:opacity-100 active:cursor-grabbing"
        >
          <GripVertical size={14} strokeWidth={1.5} aria-hidden="true" />
        </button>

        <div
          className={cn(
            'min-w-0',
            attrs.align === 'left' && 'mr-auto',
            attrs.align === 'center' && 'mx-auto',
            attrs.align === 'full' && 'w-full',
          )}
          style={{ width: attrs.align === 'full' ? '100%' : `${attrs.widthPct}%` }}
        >
          <img
            src={src}
            alt={attrs.description || attrs.caption || 'A photograph in this entry'}
            className="block w-full border border-rule bg-sunk object-cover"
            draggable={false}
          />

          <div className="mt-2 flex flex-wrap items-center gap-2 border-t border-rule pt-2">
            <span className="flex items-center border border-rule bg-surface">
              <AlignButton
                active={attrs.align === 'left'}
                label="Align left"
                onClick={() => align('left')}
              >
                <AlignLeft size={13} strokeWidth={1.5} aria-hidden="true" />
              </AlignButton>
              <AlignButton
                active={attrs.align === 'center'}
                label="Centre"
                onClick={() => align('center')}
              >
                <AlignCenter size={13} strokeWidth={1.5} aria-hidden="true" />
              </AlignButton>
              <AlignButton
                active={attrs.align === 'full'}
                label="Full measure"
                onClick={() => align('full')}
              >
                <Maximize2 size={13} strokeWidth={1.5} aria-hidden="true" />
              </AlignButton>
            </span>

            <label className="flex items-center gap-2 text-[10px] font-mono uppercase tracking-[0.12em] text-muted">
              Width
              <input
                type="range"
                min={25}
                max={100}
                step={5}
                value={attrs.widthPct}
                disabled={attrs.align === 'full'}
                onChange={(event) => updateAttributes({ widthPct: Number(event.target.value) })}
                className="h-1 w-24 accent-ochre disabled:opacity-40"
              />
              <span className="numeral w-8 text-[10px] text-muted">
                {attrs.align === 'full' ? '100%' : `${attrs.widthPct}%`}
              </span>
            </label>

            <button
              type="button"
              onClick={() => deleteNode()}
              className="ml-auto flex h-7 items-center gap-1.5 px-1.5 text-[11px] text-muted transition-colors hover:text-danger"
            >
              <Trash2 size={13} strokeWidth={1.5} aria-hidden="true" />
              Remove
            </button>
          </div>

          <input
            value={attrs.caption}
            onChange={(event) => updateAttributes({ caption: event.target.value })}
            placeholder="Add a caption"
            aria-label="Image caption"
            className="mt-2 w-full border-0 border-b border-transparent bg-transparent px-0 py-1 font-serif text-[14px] italic text-muted placeholder:text-muted/50 focus:border-rule focus:outline-none"
          />
          <input
            value={attrs.description}
            onChange={(event) => updateAttributes({ description: event.target.value })}
            placeholder="Describe the image for screen readers"
            aria-label="Image description"
            className="mt-1 w-full border-0 bg-transparent px-0 py-1 font-mono text-[10px] uppercase tracking-[0.1em] text-muted/80 placeholder:text-muted/40 focus:outline-none"
          />
        </div>
      </div>
    </NodeViewWrapper>
  )
}

export const ImageBlock = Node.create({
  name: 'imageBlock',
  group: 'block',
  atom: true,
  selectable: true,
  isolating: true,
  draggable: false,

  addAttributes() {
    return {
      assetId: { default: null },
      widthPct: { default: 100 },
      align: { default: 'center' },
      caption: { default: '' },
      description: { default: '' },
    }
  },

  parseHTML() {
    return [{ tag: 'figure[data-image-block]' }]
  },

  renderHTML({ HTMLAttributes }) {
    return ['figure', mergeAttributes(HTMLAttributes, { 'data-image-block': '' })]
  },

  addNodeView() {
    return ReactNodeViewRenderer(ImageBlockView)
  },
})
