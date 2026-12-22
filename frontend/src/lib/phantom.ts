/** The Phantom browser extension. Money only moves when you approve it there. */
interface PhantomProvider {
  isPhantom?: boolean;
  connect: () => Promise<{ publicKey: { toString: () => string } }>;
  signMessage: (message: Uint8Array, display: "utf8") => Promise<{ signature: Uint8Array }>;
  request: (args: { method: string; params: object }) => Promise<{ signature: string }>;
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

/** `transaction` is a complete unsigned transaction in base58, built by the server. */
export async function sendTransaction(transaction: string): Promise<string> {
  const wallet = provider();
  await wallet.connect();
  const { signature } = await wallet.request({
    method: "signAndSendTransaction",
    params: { message: transaction },
  });
  return signature;
}
