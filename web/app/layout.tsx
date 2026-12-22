import type { Metadata, Viewport } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "TraceProof", template: "%s · TraceProof" },
  description: "Investigates account alerts through the transaction graph and checks every factual claim.",
};
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <a className="skip" href="#main">Skip to content</a>
        <header className="bar">
          <Link href="/" className="brand">TraceProof</Link>
          <nav aria-label="Main">
            <Link href="/">Alerts</Link><Link href="/results/">Results</Link><Link href="/how/">How it works</Link>
          </nav>
        </header>
        <main id="main">{children}</main>
        <footer>Cases use synthetic data from IBM AMLworld. No real person or account appears here. A research project, not a product.</footer>
      </body>
    </html>
  );
}
