/** API istekleri aynı köken üzerinden backend'e aktarılır: çerez SameSite=Strict çalışır, CORS gerekmez. */
const backend = process.env.BACKEND_URL || "http://localhost:8000";

export default {
  output: "standalone",
  poweredByHeader: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/api/:path*` }];
  },
};
