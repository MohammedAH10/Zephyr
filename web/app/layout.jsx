import "./globals.css";

export const metadata = {
  title: "Zephyr — Voice Activated AI Agent",
  description: "Voice activated AI research assistant",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en" className="dark">
      <body>{children}</body>
    </html>
  );
}
