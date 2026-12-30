# Planespotter's image builds

The lab builds Planespotter's images itself, on its shared-services VKS cluster, and deploys
them through a pull request:

1. **Poll.** The CronJob `poller` reads the head of the `vcf` branch every minute. When a commit
   changes a service's directory (`api-server`, `frontend`, `adsb-sync` or `db-install`) or this
   one, it starts a PipelineRun named after the commit. GitHub cannot reach the lab, so nothing
   waits for a webhook.
2. **Build.** The Tekton Pipeline `planespotter-images` builds the four images side by side with
   BuildKit, each from its own Dockerfile in its own copy of the commit, and pushes them to the
   lab's Harbor, tagged with the commit's first 12 characters and with `vcf`, which each build
   moves to itself, and with the commit as the manifest's annotation
   `org.opencontainers.image.revision`. A run claims no volume, so it needs no storage class and
   its builds can run on different nodes.
3. **Promote.** Kargo's Warehouse `planespotter` ([../promotion](../promotion)) follows each
   image's `vcf` and makes the build into Freight once all four images' annotations name its
   commit. Promoting the Freight to the Stage `lab`,
   by hand in Kargo's UI, pins the four digests in
   [../ai/kustomization.yaml](../ai/kustomization.yaml) on a branch from the head of `vcf` and
   opens a pull request for it. The lab has Kargo's promotion in place, so the pipeline's last
   task opens none; where the ConfigMap `promotion` does not say `kargo`, that task opens the pull
   request itself, on a branch `build/<commit>`.
4. **Deploy.** Merging the pull request is the deploy: Argo CD rolls the app out at those
   digests. The merge changes only that file, so it starts no build.

## What the lab provides

- Tekton, from the VKS add-on `tekton-operator`, with Tekton Pipelines and its dashboard, and
  External Secrets, both on the cluster
- the namespace `planespotter-builds`, at the `privileged` Pod Security level, which BuildKit
  needs
- the ConfigMap `build-settings`, whose `registry` is the Harbor project to push to, and, where
  the lab's network blocks PyPI or npm, `pip-index-url`, `pip-trusted-host` and `npm-registry`
  for its package mirror, which the builds pass to the Dockerfiles' build arguments; and the
  ConfigMap `buildkit`, with the lab's root CA as `ca.crt` and the `buildkitd.toml` that points
  BuildKit at it
- the ConfigMap `promotion`, whose `by` is `kargo` once Kargo's promotion is in place, which
  stands the pipeline's pull request down, and `pipeline` otherwise
- Kargo 1.12.8, on the same cluster, and the Application that applies [../promotion](../promotion),
  whose GitHub login comes from the same key-value secret `<cluster>-github`
- in the Secret Store, two key-value secrets of the cluster: `<cluster>-harbor-push`, with
  `registry`, `username` and `password` for a robot account that may push to the project, and
  `<cluster>-github`, with `token`, a fine-grained token for this repository with read and write
  access to Contents and Pull requests
- the Argo CD Application that applies this directory, with the cluster, its Supervisor
  namespace and the keys patched into [secret-store.yaml](secret-store.yaml)

## Promote a build

In Kargo's UI, at `https://kargo.apps.<lab domain>/`, the project `planespotter` shows each build
as Freight; promote it to the Stage `lab` and the promotion opens the pull request, then waits for
its merge. Kargo looks for new builds every five minutes; the Warehouse's refresh looks at once.

## Watch a build

The Tekton dashboard, at `https://tekton.apps.<lab domain>/`, shows each PipelineRun and its
logs. From a shell, where `<commit>` is the commit's first 12 characters:

```bash
kubectl -n planespotter-builds get pipelineruns
kubectl -n planespotter-builds logs -l tekton.dev/pipelineRun=planespotter-images-<commit> --all-containers
kubectl -n planespotter-builds logs job/<the poller's latest job>
```
