/** Who runs SignalMind and how to reach them. Both are built into the pages. */
export const OPERATOR = process.env.NEXT_PUBLIC_OPERATOR || "[legal name]";

const EMAIL = process.env.NEXT_PUBLIC_CONTACT_EMAIL;

export function Contact() {
  return EMAIL ? (
    <a href={`mailto:${EMAIL}`}>{EMAIL}</a>
  ) : (
    <>[contact address]</>
  );
}
