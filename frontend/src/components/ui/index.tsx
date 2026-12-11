import type { ComponentPropsWithRef, FormHTMLAttributes, HTMLAttributes } from 'react'

function classes(base: string, extra?: string) {
  return extra ? `${base} ${extra}` : base
}

type ButtonProps = ComponentPropsWithRef<'button'> & {
  variant?: 'primary' | 'secondary' | 'text' | 'quiet'
}

export function Button({ variant = 'primary', className, ...props }: ButtonProps) {
  return <button {...props} className={classes(`ui-button ui-button--${variant}`, className)} />
}

export function Input({ className, ...props }: ComponentPropsWithRef<'input'>) {
  return <input {...props} className={classes('ui-control', className)} />
}

export function Select({ className, ...props }: ComponentPropsWithRef<'select'>) {
  return <select {...props} className={classes('ui-control', className)} />
}

export function Textarea({ className, ...props }: ComponentPropsWithRef<'textarea'>) {
  return <textarea {...props} className={classes('ui-control', className)} />
}

type CardProps =
  | (HTMLAttributes<HTMLElement> & { as?: 'section' | 'article' | 'aside' })
  | (FormHTMLAttributes<HTMLFormElement> & { as: 'form' })

export function Card(props: CardProps) {
  if (props.as === 'form') {
    const { as: Tag, className, ...formProps } = props
    return <Tag {...formProps} className={classes('ui-card', className)} />
  }
  const { as: Tag = 'section', className, ...sectionProps } = props
  return <Tag {...sectionProps} className={classes('ui-card', className)} />
}

export function Badge({
  className,
  tone = 'neutral',
  ...props
}: ComponentPropsWithRef<'span'> & { tone?: 'neutral' | 'draft' | 'reviewed' | 'final' }) {
  return <span {...props} className={classes(`ui-badge ui-badge--${tone}`, className)} />
}

type HeadingProps = ComponentPropsWithRef<'h1'> & {
  as: 'h1' | 'h2' | 'h3' | 'h4'
}

export function Heading({ as: Tag, ...props }: HeadingProps) {
  return <Tag {...props} />
}

type TextProps = ComponentPropsWithRef<'p'> & {
  tone?: 'default' | 'muted' | 'notice' | 'error'
}

export function Text({ tone = 'default', className, ...props }: TextProps) {
  return <p {...props} className={classes(`ui-text--${tone}`, className)} />
}
