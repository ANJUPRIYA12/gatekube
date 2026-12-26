import type { Metadata } from "next";
import Link from "next/link";

import "./globals.css";

export const metadata: Metadata = {
  title: "gatekube — version-aware answers from the Kubernetes docs",
  description:
    "Ask the Kubernetes docs for the exact version you run. Every statement is cited; unsupported questions are refused.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <header>
          <nav aria-label="Main">
            <Link href="/" className="brand">
              gatekube
            </Link>
            <Link href="/">Ask</Link>
            <Link href="/quality">Quality</Link>
          </nav>
        </header>
        <main>{children}</main>
        <footer className="muted">
          Answers come only from the Kubernetes documentation of the version you pick. Docs ©
          The Kubernetes Authors, CC BY 4.0.
        </footer>
      </body>
    </html>
  );
}
