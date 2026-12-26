import { AskForm } from "@/components/AskForm";

export default function AskPage() {
  return (
    <>
      <h1>Ask the Kubernetes docs</h1>
      <p className="muted">
        Pick your Kubernetes version. Every sentence in an answer links to the documentation
        section it comes from. If the docs for that version don&apos;t support an answer, you
        get the closest sections instead of a guess.
      </p>
      <AskForm />
    </>
  );
}
