import { Check, ChevronDown } from 'lucide-react'
import type {
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
  TextareaHTMLAttributes,
} from 'react'
import { useId } from 'react'

import { cn } from '../lib/cn'

type FieldShellProps = {
  label: string
  htmlFor: string
  hint?: string
  error?: string
  hintId: string
  errorId: string
  children: ReactNode
}

function FieldShell({
  label,
  htmlFor,
  hint,
  error,
  hintId,
  errorId,
  children,
}: FieldShellProps) {
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={htmlFor} className="eyebrow">
        {label}
      </label>
      {children}
      {error ? (
        <p id={errorId} className="text-[12px] text-danger">
          {error}
        </p>
      ) : hint ? (
        <p id={hintId} className="text-[12px] text-muted">
          {hint}
        </p>
      ) : null}
    </div>
  )
}

const RULED =
  'w-full rounded-none border-0 border-b border-field-line bg-transparent px-0 py-2 text-[15px] text-ink placeholder:text-muted/60 transition-colors hover:border-ink-soft focus:border-ochre'

export type InputProps = InputHTMLAttributes<HTMLInputElement> & {
  label: string
  hint?: string
  error?: string
}

export function Input({ label, hint, error, className, id, ...rest }: InputProps) {
  const generated = useId()
  const fieldId = id ?? generated
  const hintId = `${fieldId}-hint`
  const errorId = `${fieldId}-error`
  return (
    <FieldShell
      label={label}
      htmlFor={fieldId}
      hint={hint}
      error={error}
      hintId={hintId}
      errorId={errorId}
    >
      <input
        id={fieldId}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errorId : hint ? hintId : undefined}
        className={cn(RULED, error && 'border-danger', className)}
        {...rest}
      />
    </FieldShell>
  )
}

export type TextareaProps = TextareaHTMLAttributes<HTMLTextAreaElement> & {
  label: string
  hint?: string
  error?: string
}

export function Textarea({ label, hint, error, className, id, ...rest }: TextareaProps) {
  const generated = useId()
  const fieldId = id ?? generated
  const hintId = `${fieldId}-hint`
  const errorId = `${fieldId}-error`
  return (
    <FieldShell
      label={label}
      htmlFor={fieldId}
      hint={hint}
      error={error}
      hintId={hintId}
      errorId={errorId}
    >
      <textarea
        id={fieldId}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errorId : hint ? hintId : undefined}
        className={cn(
          RULED,
          'min-h-24 resize-none leading-relaxed',
          error && 'border-danger',
          className,
        )}
        {...rest}
      />
    </FieldShell>
  )
}

export type SelectProps = SelectHTMLAttributes<HTMLSelectElement> & {
  label: string
  hint?: string
  error?: string
  options: Array<{ value: string; label: string }>
}

export function Select({ label, hint, error, options, className, id, ...rest }: SelectProps) {
  const generated = useId()
  const fieldId = id ?? generated
  const hintId = `${fieldId}-hint`
  const errorId = `${fieldId}-error`
  return (
    <FieldShell
      label={label}
      htmlFor={fieldId}
      hint={hint}
      error={error}
      hintId={hintId}
      errorId={errorId}
    >
      <div className="relative">
        <select
          id={fieldId}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorId : hint ? hintId : undefined}
          className={cn(RULED, 'cursor-pointer appearance-none pr-7', className)}
          {...rest}
        >
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        <ChevronDown
          aria-hidden="true"
          size={15}
          strokeWidth={1.5}
          className="pointer-events-none absolute right-0 top-1/2 -translate-y-1/2 text-muted"
        />
      </div>
    </FieldShell>
  )
}

export type CheckboxProps = Omit<InputHTMLAttributes<HTMLInputElement>, 'type'> & {
  label: string
}

export function Checkbox({ label, className, id, checked, ...rest }: CheckboxProps) {
  const generated = useId()
  const fieldId = id ?? generated
  return (
    <label
      htmlFor={fieldId}
      className={cn('inline-flex cursor-pointer items-center gap-2.5 text-sm text-ink', className)}
    >
      <span className="relative flex h-4 w-4 items-center justify-center rounded-xs border border-field-line bg-transparent">
        <input
          id={fieldId}
          type="checkbox"
          checked={checked}
          className="peer absolute inset-0 h-full w-full cursor-pointer appearance-none rounded-xs checked:border-ink checked:bg-ink"
          {...rest}
        />
        <Check
          aria-hidden="true"
          size={12}
          strokeWidth={2.5}
          className="pointer-events-none relative text-paper opacity-0 peer-checked:opacity-100"
        />
      </span>
      {label}
    </label>
  )
}

export type ToggleProps = {
  label: string
  checked: boolean
  onChange: (checked: boolean) => void
  hint?: string
}

export function Toggle({ label, checked, onChange, hint }: ToggleProps) {
  const hintId = useId()
  return (
    <div className="flex items-start justify-between gap-4">
      <div className="flex flex-col gap-0.5">
        <span className="text-sm text-ink">{label}</span>
        {hint ? (
          <span id={hintId} className="text-[12px] text-muted">
            {hint}
          </span>
        ) : null}
      </div>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        aria-describedby={hint ? hintId : undefined}
        onClick={() => onChange(!checked)}
        className={cn(
          'relative mt-0.5 h-5 w-9 shrink-0 rounded-xs border transition-colors duration-150',
          checked ? 'border-ink bg-ink' : 'border-field-line bg-transparent hover:border-ink-soft',
        )}
      >
        <span
          aria-hidden="true"
          className={cn(
            'absolute top-[3px] h-3 w-3.5 rounded-xs transition-all duration-150',
            checked ? 'left-[18px] bg-paper' : 'left-[3px] bg-muted',
          )}
        />
      </button>
    </div>
  )
}
