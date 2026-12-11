/** A visual " · " that screen readers hear as a comma instead of "dot". */
export default function Separator() {
  return (
    <>
      <span aria-hidden="true"> · </span>
      <span className="sr-only">, </span>
    </>
  )
}
