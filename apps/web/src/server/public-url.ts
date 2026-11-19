import dns, { type LookupAddress, type LookupOptions } from "node:dns";
import { BlockList, isIP } from "node:net";
import { ApiError } from "./http";

// Customer URLs (webhooks now; tools and LLM endpoints later) must not reach private networks
// (docs/architecture.md, "Guards enforced in code"). Checked when a URL is saved and again on
// every connection, so a DNS answer that changes after the check cannot point inside.

const BLOCKED = new BlockList();
for (const [net, prefix] of [
  ["0.0.0.0", 8], ["10.0.0.0", 8], ["100.64.0.0", 10], ["127.0.0.0", 8], ["169.254.0.0", 16],
  ["172.16.0.0", 12], ["192.0.0.0", 24], ["192.0.2.0", 24], ["192.88.99.0", 24], ["192.168.0.0", 16],
  ["198.18.0.0", 15], ["198.51.100.0", 24], ["203.0.113.0", 24], ["224.0.0.0", 4], ["240.0.0.0", 4],
] as const) BLOCKED.addSubnet(net, prefix, "ipv4");
for (const [net, prefix] of [
  ["::", 128], ["::1", 128], ["64:ff9b::", 96], ["64:ff9b:1::", 48], ["100::", 64], ["2001::", 23],
  ["2001:db8::", 32], ["2002::", 16], ["fc00::", 7], ["fe80::", 10], ["fec0::", 10], ["ff00::", 8],
] as const) BLOCKED.addSubnet(net, prefix, "ipv6");

export function isPublicAddress(address: string): boolean {
  const family = isIP(address);
  if (family === 4) return !BLOCKED.check(address, "ipv4");
  if (family !== 6) return false;
  const mapped = /^::ffff:(\d+\.\d+\.\d+\.\d+)$/i.exec(address);
  if (mapped) return isPublicAddress(mapped[1]);
  if (/^::ffff:/i.test(address)) return false; // mapped address written in hex
  return !BLOCKED.check(address, "ipv6");
}

type LookupCallback = (err: NodeJS.ErrnoException | null, address: string | LookupAddress[], family?: number) => void;

/** A `lookup` for http(s).request that refuses hosts resolving to any private address. */
export function publicLookup(hostname: string, options: LookupOptions, callback: LookupCallback): void {
  dns.lookup(hostname, { ...options, all: true }, (err, addresses) => {
    if (err) return callback(err, []);
    if (addresses.length === 0 || addresses.some((a) => !isPublicAddress(a.address))) {
      const e: NodeJS.ErrnoException = new Error(`${hostname} resolves to a private or reserved address`);
      e.code = "EPRIVATEADDR";
      return callback(e, []);
    }
    if (options.all) return callback(null, addresses);
    return callback(null, addresses[0].address, addresses[0].family);
  });
}

/** Validates a customer-supplied URL: HTTPS, no credentials, public host. Throws a 422. */
export async function assertPublicHttpsUrl(raw: string): Promise<URL> {
  const reject = (why: string) => new ApiError(422, "url_not_allowed", `URL not allowed: ${why}`);
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    throw reject("not a valid URL");
  }
  if (url.protocol !== "https:") throw reject("must use https");
  if (url.username || url.password) throw reject("must not contain credentials");
  const host = url.hostname.replace(/^\[|\]$/g, "");
  if (host === "localhost" || host.endsWith(".localhost") || host.endsWith(".local") || host.endsWith(".internal")) {
    throw reject("private host name");
  }
  if (isIP(host)) {
    if (!isPublicAddress(host)) throw reject("private or reserved address");
    return url;
  }
  let addresses: LookupAddress[];
  try {
    addresses = await dns.promises.lookup(host, { all: true });
  } catch {
    throw reject("host name does not resolve");
  }
  if (addresses.length === 0 || addresses.some((a) => !isPublicAddress(a.address))) {
    throw reject("host resolves to a private or reserved address");
  }
  return url;
}
