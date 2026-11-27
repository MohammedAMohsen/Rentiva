# Slice 02 local and Postman guide

Use a disposable local database and fresh test accounts. Import both files in `postman/`, select the local environment and open **Slice 02** in the collection. Use the same hostname throughout.

## Reproduce the HTTP flow and benchmark

From the project root:

```bash
backend/.venv/bin/python backend/scripts/verify_slice02.py --output /tmp/rentiva-slice02.json
```

Prerequisites are the existing Python environment, PostgreSQL with permission to create a disposable database, Redis, Nginx and curl. The verifier accepts the documented local DB configuration and Unix sockets. It creates its own database, signing key, image fixtures and local processes, and removes them after the run. It sends every request in the Slice 02 folder through curl, checks documented response fields and measures the warmed search and comparison paths with Gunicorn and PostgreSQL. Use `--functional-only` to run the HTTP and worker checks without timing assertions. The verifier uses synthetic accounts and never contacts an external provider.

## Run the requests manually

1. Start the development server, Redis and a Celery worker using the commands in [SLICE-01-LOCAL.md](SLICE-01-LOCAL.md#try-the-api-manually). Set `DB_NAME` to a disposable local database before migrating. Use an activated manager bootstrapped with `bootstrap_manager`. Invite a second activated account with only `operations` using the Slice 01 flow. Keep an activated customer account with no staff grants.
2. Log in with each account using Slice 01 request 04. Copy the operations and customer access tokens to the local `operations_token` and `customer_token` variables. Log in as the manager last so `access_token` belongs to that manager. Slice 02 staff requests use Bearer tokens. Public requests explicitly omit auth. The collection has no new scripts.
3. Run 01–07. Copy returned IDs into the environment variables named by each request. 08 returns 404 for a draft. Run 09–13 to publish prices and models. Repeating 09 with the same current values returns the same price version. Run 14–15 to check exact SKU ranking and comparison order.
4. Run 16–20 to publish a package and a sample policy. Save the package ID. Policy terms are display content. The operating flags stay closed. Run 21–23 as the operations account, saving the unit and block IDs. Cancellation keeps the existing maintenance row. 24 must return 403 for the customer.
5. Attach a local non-image file in 25, save the returned ID, then poll 26 until `422 file_invalid`. Attach a valid JPEG, PNG or WebP in 27 and poll 28 for `ready`. The reused upload scope is 10 per minute and the same 10 MiB, 50M pixels and 512 px limits apply. Copy `preview.download_reference` into `catalog_preview_reference`. Run 29 as the uploader to preview the private WebP with that five-minute `X-File-Reference`. Run 30 to link the verified derivative. 31 returns WebP to an anonymous client with a revalidation requirement. File metadata is scoped to the uploader and grant.
6. Run 32–34. The model remains readable in staff history while the old public image and the package become unavailable. Use a fresh database to repeat the complete create sequence.

Public prices are illustrative integer minor-unit values with `currency: null` until O-01. Catalog reads report `availability: not_checked` while dated capacity awaits slice 03. No sample settings authorize commercial operations.


## NEED-001 card image follow-up

After30 links the verified image, run30a and30b before31.30a returns the two
search cards: alpha-7 has `{position:1, labels:{ar,en}, url}`; alpha-70 has
`card_image:null`.30b shows the same projection in detail and `images[0]`.
Request33a after archiving: only alpha-70/null remains;33 still verifies the old
image URL404. Request14/comparison15 demonstrate null before image linking.
The existing curl verifier resolves example URL placeholders from the actual
upload/base URL, validates all three requests and downloads the returned card URL
itself as normalized WebP. Its Nginx fixture preserves the original Host including
the disposable port. An initial failure with stripped Host is retained in the
follow-up evidence; no production proxy configuration was changed.

The measured02 fixture now includes three normalized images per benchmark model
(900 READY linked images) copied from the actually processed synthetic upload in
that invocation's private temporary storage. Only the02 image benchmark opts in;
shared fixtures used by other verifiers retain their existing content. Search and
comparison keep the400ms p95 target,20 warmups/100 samples, C1/C5. This measures
API responses with card metadata, not browser rendering or image-network latency.
