# Publishing

## Publish a version

1. In `CHANGELOG.md`, rename the `Unreleased` section to `X.Y.Z - YYYY-MM-DD`.
2. In `WebSerMan/metadata.txt`, set `version=X.Y.Z` and copy the changes of this version into `changelog`.
3. Commit on `main`, then tag this commit with the version number, without prefix, and push both:

    ```sh
    git tag -a X.Y.Z -m "X.Y.Z"
    git push origin main X.Y.Z
    ```

4. The workflow `package_and_release.yml` creates a GitHub release with the plugin zip. It runs only for a tag of the form `X.Y.Z`, and fails if the tag is not the version of `metadata.txt`.
5. Download this zip, test it in QGIS, then upload it to <https://plugins.qgis.org/>.

In the changelog of `metadata.txt`, the lines after the first one must start with a space:

```ini
changelog=X.Y.Z
 - First change
 - Second change
```

## Documentation

The documentation is built by Read the Docs with `.readthedocs.yaml`. The project must be created once on <https://readthedocs.org/>, under the name `webserman`, from the GitHub repository. The address <https://webserman.readthedocs.io/> is the `homepage` of `metadata.txt`.
