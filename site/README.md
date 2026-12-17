# Spotter beta site

Public docs for the Spotter beta, published at [beta.totallynotspying.ca](https://beta.totallynotspying.ca).

The pages are an [Astro Starlight](https://starlight.astro.build/) site in `src/content/docs/`. The sidebar is set in `astro.config.mjs`. Pages that are still stubs say so on the page. The hosting (private S3 bucket, CloudFront, certificate) is the `static_site` Terraform module in `infra/`.

## Preview

```sh
cd site
npm ci
npm run dev
```

The dev server prints a localhost URL. `npm run build && npm run preview` serves the production build.

## Publish

Apply the Terraform in `infra/environments/ca-central-1` first. Add the certificate validation records and the `beta` CNAME in Cloudflare as DNS-only, using the `beta_site_cert_validation_records` and `beta_site_cloudfront_domain` outputs.

Then, from this directory, with AWS credentials for the account:

```sh
export BETA_SITE_BUCKET=...              # output beta_site_bucket
export BETA_SITE_DISTRIBUTION_ID=...     # output beta_site_distribution_id
./deploy.sh
```

`deploy.sh` builds the site, syncs `dist/` to the bucket, and invalidates CloudFront. HTML is cached with `must-revalidate`. Other files get a one-year cache.
