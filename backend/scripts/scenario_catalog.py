"""Publish and search the catalog through Postman requests, and measure its reads."""

import argparse
import concurrent.futures
import json
import re
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

from PIL import Image
from scenario_harness import BACKEND, Client, run

CAPTURE_IDS = {
    "Publish sector": "sector_id",
    "Create category": "category_id",
    "Create brand": "brand_id",
    "Create tag": "tag_id",
    "Define filterable specification": "specification_id",
    "Draft first model": "model_id",
    "Draft second model": "second_model_id",
    "Create package": "package_id",
    "Register unit": "unit_id",
    "Schedule unit maintenance": "block_id",
    "Upload invalid image": "invalid_image_id",
    "Upload valid catalog image": "catalog_image_id",
}
IMAGE_POLLS = ("Poll rejected image", "Poll ready catalog image")


def postman_variables(proxy_port, manager):
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import StaffAccess, User

    operator = User.objects.get(username="fixture3")
    customer = User.objects.get(username="fixture5")
    StaffAccess.objects.filter(user=operator).update(grants=["operations"])
    return {
        "base_url": f"http://127.0.0.1:{proxy_port}",
        "access_token": str(AccessToken.for_user(manager)),
        "operations_token": str(AccessToken.for_user(operator)),
        "customer_token": str(AccessToken.for_user(customer)),
    }


def resolve(value, variables):
    return re.sub(r"{{(\w+)}}", lambda match: str(variables[match[1]]), value)


def curl_postman(request, variables, image):
    method = request["method"]
    target = resolve(request["url"], variables)
    command = ["curl", "--disable", "-sS", "--max-time", "10", "-w", "\n%{http_code}", "-X", method]
    auth = request.get("auth", {})
    if auth.get("type") != "noauth":
        token = auth.get("bearer", [{"value": "{{access_token}}"}])[0]["value"]
        command += ["-H", f"Authorization: Bearer {resolve(token, variables)}"]
    for header in request["header"]:
        value = resolve(header["value"], variables)
        command += ["-H", f"{header['key']}: {value}"]
    body = request.get("body", {})
    data = None
    if body.get("mode") == "raw":
        command += ["--data-binary", "@-"]
        data = resolve(body["raw"], variables).encode()
    if body.get("mode") == "formdata":
        command += ["-F", "purpose=catalog_image", "-F", f"file=@{image}"]
    result = subprocess.run([*command, target], input=data, capture_output=True)
    if result.returncode:
        raise RuntimeError(
            f"curl failed during the isolated HTTP exercise (exit {result.returncode})."
        )
    content, code = result.stdout.rsplit(b"\n", 1)
    return int(code), content


def matches_example(actual, expected, *, capture_id=False):
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            key in actual and matches_example(actual[key], value)
            for key, value in expected.items()
            if not (capture_id and key == "id")
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(
                matches_example(item, sample) for item, sample in zip(actual, expected, strict=True)
            )
        )
    return actual == expected


def verify_postman(proxy_port, manager, check):
    collection = BACKEND.parent / "postman" / "Rentiva.postman_collection.json"
    folder = next(
        item
        for item in json.loads(collection.read_text())["item"]
        if item["name"].startswith("Slice 02 ")
    )
    variables = postman_variables(proxy_port, manager)
    with tempfile.TemporaryDirectory(prefix="rentiva-catalog-images-") as directory:
        invalid = Path(directory) / "invalid.png"
        invalid.write_bytes(b"invalid image fixture")
        valid = Path(directory) / "valid.png"
        Image.new("RGB", (800, 400), color="green").save(valid)

        for item in folder["item"]:
            title = item["name"].split(" ", 1)[1]
            example = item["response"][0]
            image = invalid if title == "Upload invalid image" else valid
            deadline = time.monotonic() + 15
            while True:
                code, content = curl_postman(item["request"], variables, image)
                decoded = json.loads(content) if example["body"] and content else None
                if title not in IMAGE_POLLS or not decoded or decoded.get("state") != "pending":
                    break
                if time.monotonic() >= deadline:
                    raise AssertionError("Catalog worker did not finish processing an upload.")
                time.sleep(0.15)
            check(item["name"], code, example["code"])
            if example["body"]:
                expected = json.loads(resolve(example["body"], variables))
                check(
                    f"{item['name']} response fields",
                    matches_example(
                        decoded,
                        expected,
                        capture_id=title in CAPTURE_IDS or title == "Cancel maintenance block",
                    ),
                    True,
                )
            if title in CAPTURE_IDS:
                variables[CAPTURE_IDS[title]] = decoded["id"]
            if title == "List searches without a result":
                variables["search_miss_id"] = decoded["results"][0]["id"]
            if title == "Poll ready catalog image":
                variables["catalog_preview_reference"] = decoded["preview"]["download_reference"]
            if title == "Compare the two versions of a photo":
                variables["photo_preview_reference"] = (
                    decoded["versions"]["original"]["preview"]["download_reference"]
                )
            if title == "Read card image from catalog list":
                code, content = curl_postman(
                    {
                        "method": "GET",
                        "url": decoded["results"][0]["card_image"]["url"],
                        "auth": {"type": "noauth"},
                        "header": [],
                    },
                    variables,
                    image,
                )
                check("Returned card image URL is fetchable", code, 200)
                check(
                    "Returned card image URL is normalized WebP", content.startswith(b"RIFF"), True
                )
            if title in (
                "Preview verified image privately", "Preview one version privately",
                "Download published WebP", "Download the large copy",
            ):
                check(f"{title} returns normalized WebP", content.startswith(b"RIFF"), True)


def seed_benchmark_catalog():
    from apps.catalog.models import (
        Brand,
        Category,
        EquipmentModel,
        ModelAlias,
        ModelPriceVersion,
        Package,
        PackageComponent,
        PackageVersion,
        Sector,
    )
    from apps.rentals.models import Unit

    sectors = Sector.objects.bulk_create(
        [
            Sector(
                slug=f"sector-{number}",
                labels={"ar": f"قطاع {number}", "en": f"Sector {number}"},
                published=True,
            )
            for number in range(3)
        ]
    )
    categories = Category.objects.bulk_create(
        [
            Category(
                sector=sectors[number // 10],
                slug=f"category-{number}",
                labels={"ar": f"فئة {number}", "en": f"Category {number}"},
                label_key=f"فئة {number} category {number}",
            )
            for number in range(30)
        ]
    )
    brand = Brand.objects.create(
        slug="benchmark-brand",
        labels={"ar": "تجريبي", "en": "Benchmark"},
        label_key="تجريبي benchmark",
    )
    equipment = EquipmentModel.objects.bulk_create(
        [
            EquipmentModel(
                category=categories[number // 10],
                brand=brand,
                sku=f"LAB-{number}",
                sku_key=f"lab-{number}",
                slug=f"bench-{number}",
                names={"ar": f"معدات {number}", "en": f"Fixture {number}"},
                name_ar_key=f"معدات {number}",
                name_en_key=f"fixture {number}",
                status="published",
            )
            for number in range(300)
        ]
    )
    ModelAlias.objects.bulk_create(
        [
            ModelAlias(
                model=item,
                language="en",
                value=f"Device {number}",
                normalized_value=f"device {number}",
            )
            for number, item in enumerate(equipment)
        ]
    )
    ModelPriceVersion.objects.bulk_create(
        [
            ModelPriceVersion(model=item, version=1, daily_minor=100 + number, deposit_minor=300)
            for number, item in enumerate(equipment)
        ]
    )
    Unit.objects.bulk_create(
        [
            Unit(model=item, asset_no=f"BENCH-{item.pk}-{number}")
            for item in equipment
            for number in range(5)
        ]
    )
    packages = Package.objects.bulk_create(
        [Package(slug=f"bench-package-{number}", status="published") for number in range(30)]
    )
    versions = PackageVersion.objects.bulk_create(
        [
            PackageVersion(
                package=item, version=1, labels={"ar": "حزمة اختبار", "en": "Test package"}
            )
            for item in packages
        ]
    )
    PackageComponent.objects.bulk_create(
        [
            PackageComponent(
                package_version=revision, model=equipment[number * 10], quantity=1, essential=True
            )
            for number, revision in enumerate(versions)
        ]
    )
    for item, revision in zip(packages, versions, strict=True):
        item.current_version = revision
    Package.objects.bulk_update(packages, ["current_version"])
    return equipment


def seed_benchmark_images(equipment):
    from django.core.files.base import ContentFile

    from apps.catalog.models import ModelImage
    from apps.files.models import FileObject
    from apps.files.services import open_verified_image
    from apps.files.storage import private_storage

    template = FileObject.objects.get(
        purpose=FileObject.Purpose.CATALOG_IMAGE, state=FileObject.State.READY
    )
    with open_verified_image(template) as handle:
        image_bytes = handle.read()
    storage = private_storage()
    images = FileObject.objects.bulk_create(
        [
            FileObject(
                owner=template.owner,
                purpose=template.purpose,
                state=template.state,
                source_key=f"benchmark/{item.pk}-{position}.upload",
                storage_key=storage.save(
                    f"benchmark/{item.pk}-{position}.webp", ContentFile(image_bytes)
                ),
                verified_type=template.verified_type,
                bytes=template.bytes,
                checksum=template.checksum,
                expires_at=template.expires_at,
            )
            for item in equipment
            for position in range(3)
        ]
    )
    ModelImage.objects.bulk_create(
        [
            ModelImage(
                model=equipment[number // 3], file=image, position=number % 3,
                labels={"ar": "صورة تجريبية", "en": "Fixture image"},
            )
            for number, image in enumerate(images)
        ]
    )


def benchmark_catalog(web_port, report):
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import User
    from apps.catalog.queries import model_cards, search_models

    seed_benchmark_images(seed_benchmark_catalog())
    report["fixture"]["catalog_benchmark"] = {
        "sectors": 3,
        "categories": 30,
        "models": 300,
        "units": 1500,
        "packages": 30,
        "ready_catalog_images": 900,
    }
    filters = {"sector": "sector-0", "q": "fixture"}
    plan = search_models(model_cards(), filters)[:10].explain(analyze=True, format="json")
    report["catalog_search_explain"] = json.loads(plan)[0]
    comparison = ",".join(f"bench-{number}" for number in range(10))
    for route, path in (
        ("catalog-search", "/api/v1/catalog/?sector=sector-0&q=fixture"),
        ("catalog-compare", f"/api/v1/catalog/compare/?models={comparison}"),
    ):
        for concurrency in (1, 5):
            first_account = 50 + 6 * len(report["benchmarks"])
            names = [f"fixture{number}" for number in range(first_account, first_account + 6)]
            accounts = User.objects.filter(username__in=names).order_by("username")
            clients = [
                Client(f"http://127.0.0.1:{web_port}", str(AccessToken.for_user(account)))
                for account in accounts
            ]

            def measure(sample, clients=clients, path=path, route=route):
                client = clients[sample % len(clients)]
                start = time.perf_counter()
                code = client.request("GET", path)[0]
                if code != 200:
                    raise AssertionError(f"{route} benchmark returned HTTP {code}.")
                return (time.perf_counter() - start) * 1000

            # Use independent accounts so each stays within the real search scope.
            for number in range(20):
                measure(number)
            with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
                samples = sorted(pool.map(measure, range(20, 120)))
            report["benchmarks"].append(
                {
                    "route": route,
                    "concurrency": concurrency,
                    "warmup": 20,
                    "samples": 100,
                    "p50_ms": round(statistics.median(samples), 2),
                    "p95_ms": round(samples[94], 2),
                    "target_p95_ms": 400,
                }
            )
            if samples[94] > 400:
                raise AssertionError(f"{route} missed the reviewed 400 ms p95 target.")


def scenario(proxy_port, web_port, manager, check, report, functional_only):
    verify_postman(proxy_port, manager, check)
    report["benchmarks_skipped"] = functional_only
    if not functional_only:
        benchmark_catalog(web_port, report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--functional-only", action="store_true")
    options = parser.parse_args()
    run(
        options.output.resolve(),
        functional_only=options.functional_only,
        name="catalog",
        scenario=scenario,
    )
