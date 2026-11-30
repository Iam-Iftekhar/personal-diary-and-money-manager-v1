import type { Editor } from '@tiptap/core'
import {
  Bold,
  Code,
  Heading1,
  Heading2,
  Highlighter,
  ImagePlus,
  Italic,
  Link2,
  List,
  ListOrdered,
  Minus,
  Quote,
  Redo2,
  Underline as UnderlineIcon,
  Undo2,
} from 'lucide-react'
import { useEffect, useReducer, useRef } from 'react'
import type { ReactNode } from 'react'

import { cn } from '../../../lib/cn'

type ToolButtonProps = {
  label: string
  active?: boolean
  disabled?: boolean
  onClick: () => void
  children: ReactNode
}

function ToolButton({ label, active, disabled, onClick, children }: ToolButtonProps) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      aria-pressed={active}
      disabled={disabled}
      onMouseDown={(event) => event.preventDefault()}
      onClick={onClick}
      className={cn(
        'flex h-8 w-8 shrink-0 items-center justify-center rounded-xs transition-colors',
        active ? 'bg-ink text-paper' : 'text-muted hover:bg-sunk hover:text-ink',
        disabled && 'opacity-30',
      )}
    >
      {children}
    </button>
  )
}

export function EditorToolbar({
  editor,
  onImages,
  uploading,
}: {
  editor: Editor
  onImages: (files: FileList) => void
  uploading: boolean
}) {
  const [, rerender] = useReducer((count: number) => count + 1, 0)
  const fileRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    const update = () => rerender()
    editor.on('transaction', update)
    editor.on('selectionUpdate', update)
    return () => {
      editor.off('transaction', update)
      editor.off('selectionUpdate', update)
    }
  }, [editor])

  const inList = editor.isActive('bulletList') || editor.isActive('orderedList')

  function setLink() {
    const previous = (editor.getAttributes('link').href as string | undefined) ?? ''
    const href = window.prompt('Link address (https://…)', previous)
    if (href === null) return
    if (!href.trim()) {
      editor.chain().focus().extendMarkRange('link').unsetLink().run()
      return
    }
    editor.chain().focus().extendMarkRange('link').setLink({ href: href.trim() }).run()
  }

  return (
    <div className="sticky top-0 z-20 -mx-1 flex items-center gap-1 overflow-x-auto border-b border-rule bg-paper/95 px-1 py-2 backdrop-blur-sm">
      <ToolButton
        label="Undo"
        disabled={!editor.can().undo()}
        onClick={() => editor.chain().focus().undo().run()}
      >
        <Undo2 size={16} strokeWidth={1.5} aria-hidden="true" />
      </ToolButton>
      <ToolButton
        label="Redo"
        disabled={!editor.can().redo()}
        onClick={() => editor.chain().focus().redo().run()}
      >
        <Redo2 size={16} strokeWidth={1.5} aria-hidden="true" />
      </ToolButton>

      <span aria-hidden="true" className="mx-1 h-5 w-px shrink-0 bg-rule" />

      <ToolButton
        label="Heading 1"
        active={editor.isActive('heading', { level: 1 })}
        onClick={() => editor.chain().focus().toggleHeading({ level: 1 }).run()}
      >
        <Heading1 size={16} strokeWidth={1.5} aria-hidden="true" />
      </ToolButton>
      <ToolButton
        label="Heading 2"
        active={editor.isActive('heading', { level: 2 })}
        onClick={() => editor.chain().focus().toggleHeading({ level: 2 }).run()}
      >
        <Heading2 size={16} strokeWidth={1.5} aria-hidden="true" />
      </ToolButton>
      <ToolButton
        label="Bold"
        active={editor.isActive('bold')}
        onClick={() => editor.chain().focus().toggleBold().run()}
      >
        <Bold size={15} strokeWidth={1.75} aria-hidden="true" />
      </ToolButton>
      <ToolButton
        label="Italic"
        active={editor.isActive('italic')}
        onClick={() => editor.chain().focus().toggleItalic().run()}
      >
        <Italic size={15} strokeWidth={1.75} aria-hidden="true" />
      </ToolButton>
      <ToolButton
        label="Underline"
        active={editor.isActive('underline')}
        onClick={() => editor.chain().focus().toggleUnderline().run()}
      >
        <UnderlineIcon size={15} strokeWidth={1.75} aria-hidden="true" />
      </ToolButton>
      <ToolButton
        label="Highlight"
        active={editor.isActive('highlight')}
        onClick={() => editor.chain().focus().toggleHighlight().run()}
      >
        <Highlighter size={15} strokeWidth={1.5} aria-hidden="true" />
      </ToolButton>
      <ToolButton
        label="Link"
        active={editor.isActive('link')}
        onClick={setLink}
      >
        <Link2 size={15} strokeWidth={1.5} aria-hidden="true" />
      </ToolButton>

      <span aria-hidden="true" className="mx-1 h-5 w-px shrink-0 bg-rule" />

      <ToolButton
        label="Bullet list"
        active={editor.isActive('bulletList')}
        onClick={() => editor.chain().focus().toggleBulletList().run()}
      >
        <List size={16} strokeWidth={1.5} aria-hidden="true" />
      </ToolButton>
      <ToolButton
        label="Numbered list"
        active={editor.isActive('orderedList')}
        onClick={() => editor.chain().focus().toggleOrderedList().run()}
      >
        <ListOrdered size={16} strokeWidth={1.5} aria-hidden="true" />
      </ToolButton>
      <ToolButton
        label="Quote"
        active={editor.isActive('blockquote') && !inList}
        onClick={() => editor.chain().focus().toggleBlockquote().run()}
      >
        <Quote size={15} strokeWidth={1.5} aria-hidden="true" />
      </ToolButton>
      <ToolButton
        label="Code block"
        active={editor.isActive('codeBlock')}
        onClick={() => editor.chain().focus().toggleCodeBlock().run()}
      >
        <Code size={15} strokeWidth={1.5} aria-hidden="true" />
      </ToolButton>
      <ToolButton
        label="Horizontal rule"
        onClick={() => editor.chain().focus().setHorizontalRule().run()}
      >
        <Minus size={16} strokeWidth={1.5} aria-hidden="true" />
      </ToolButton>

      <span aria-hidden="true" className="mx-1 h-5 w-px shrink-0 bg-rule" />

      <ToolButton
        label={uploading ? 'Uploading images' : 'Insert images'}
        disabled={uploading}
        onClick={() => fileRef.current?.click()}
      >
        <ImagePlus size={16} strokeWidth={1.5} aria-hidden="true" />
      </ToolButton>
      <input
        ref={fileRef}
        type="file"
        accept="image/jpeg,image/png,image/webp,image/gif"
        multiple
        className="sr-only"
        onChange={(event) => {
          const files = event.target.files
          if (files && files.length) onImages(files)
          event.target.value = ''
        }}
      />
    </div>
  )
}
