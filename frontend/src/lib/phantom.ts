/** The Phantom browser extension. Miko only asks it to sign messages, never to send money. */
interface PhantomProvider {
  isPhantom?: boolean;
  connect: () => Promise<{ publicKey: { toString: () => string } }>;
  signMessage: (message: Uint8Array, display: "utf8") => Promise<{ signature: Uint8Array }>;
}

declare global {
  interface Window {
    phantom?: { solana?: PhantomProvider };
  }
}

function provider(): PhantomProvider {
  const found = window.phantom?.solana;
  if (!found?.isPhantom) throw new Error("Phantom was not found in this browser.");
  return found;
}

export const hasPhantom = () => Boolean(window.phantom?.solana?.isPhantom);

export async function connectWallet(): Promise<string> {
  const { publicKey } = await provider().connect();
  return publicKey.toString();
}

export async function signText(message: string): Promise<string> {
  const { signature } = await provider().signMessage(new TextEncoder().encode(message), "utf8");
  return btoa(String.fromCharCode(...signature));
}
