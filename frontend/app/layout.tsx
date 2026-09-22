import type { ReactNode } from "react";

import { Providers } from "../lib/providers";
import "./globals.css";

export const metadata = {
  title: "Capaveo",
  description: "See upcoming demands on your time, energy, and money.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
