# Public demo on Cloud Run

`deploy.sh` puts the website online for anyone to try. It is safe to run again, and every run deploys the current
source as a new revision:

```
PROJECT=<project id> deploy/cloudrun/deploy.sh            # Git Bash on Windows, or any shell with gcloud
```

The first run needs `OPENROUTER_API_KEY` in the environment. `UPDATE_KEY=1` replaces the stored key.
`TAG=preview` deploys a revision at its own URL without sending visitors to it. Try it there, then move visitors
over with `gcloud run services update-traffic agentic-analyst --region europe-west6 --to-latest`.
`REGION` (default `europe-west6`, Zürich) and `SERVICE` (default `agentic-analyst`) can be changed.

The site is at **https://openanalyst.cloud.run**, a Cloud Run custom URL (a Preview feature, free). It was set up
once; the name is unique across Google Cloud, and deleting the mapping frees it for anyone:

```
gcloud beta run domain-mappings create --service agentic-analyst --domain openanalyst.cloud.run --region europe-west6
```

The service's own addresses keep working: https://agentic-analyst-yrcblztplq-oa.a.run.app and
https://agentic-analyst-606694492519.europe-west6.run.app.

## What it sets up

| Piece | Why |
|---|---|
| Secret `openrouter-api-key` | The key lives in Secret Manager. It is never in the image or the source. |
| Service account `analyst-demo-run` | The service runs as this account. It has no project roles and may read only that secret. |
| Artifact Registry `analyst-demo` | Holds the images that Cloud Build makes from `Dockerfile`. Cloud Build runs as the Compute Engine default service account, which gets the Cloud Run Builder role for that. |
| Cloud Run service `agentic-analyst` | One instance at most (2 vCPU, 4 GiB). It stops when nobody visits. |

## The demo settings

- `ANALYST_PUBLIC_DEMO=1`: visitors use only the default cloud models (`backends.public_demo`). The engine refuses
  any other backend, model or server address, so nobody can run a costly model on the key or make the server call
  another address. Every page also says that the data is shared and temporary.
- `ANALYST_SANDBOX_ISOLATION=seccomp` (the Linux default, set here to be explicit): every analysis run installs a
  kernel filter before any generated code runs. The kernel then refuses it the network (the Google metadata
  server included), new processes and programs, and the server's environment and memory, where the key is
  (`src/analyst_agents/sandbox.py`, decision D50). The server itself reaches the internet directly. The generated
  code also runs as an unprivileged user, behind the sandbox's own Python guards. Not covered: files. Code that got
  past those guards could read what that user can, such as other visitors' uploads, and show it in its own answer.
- The datasets, documents and runs live in the instance's memory. Every visitor sees the same ones, and they are
  gone when the instance stops (after about 15 minutes with no visitors). The Sensor Hero Case is one click away
  on the Ask page, and **Demo replay (offline)** answers its first question without calling the model.
- Uploads are capped at 30 MB, because Cloud Run accepts at most 32 MiB per request.

## Cost and limits

- There is no fixed cost. Cloud Run bills only while someone has the site open, and its free tier (180,000
  vCPU-seconds and 360,000 GiB-seconds a month per billing account) covers about 25 hours of this 2 vCPU, 4 GiB
  instance. Images in Artifact Registry past its free 0.5 GB cost about 0.10 USD per GB a month: delete old ones
  now and then.
- Each live question costs about one US cent on OpenRouter (Track A: 0.10 USD for 10 questions). To cap the
  worst case, give the demo its own OpenRouter key with a credit limit and store it with `UPDATE_KEY=1`.
- For a presentation, set `--min-instances 1` (in `deploy.sh`) to avoid the first visitor's cold start of about
  10 s. An idle instance then costs about 1 USD a day.

## Take it down

```
gcloud beta run domain-mappings delete --domain openanalyst.cloud.run --region europe-west6
gcloud run services delete agentic-analyst --region europe-west6
gcloud artifacts repositories delete analyst-demo --location europe-west6
gcloud secrets delete openrouter-api-key
gcloud iam service-accounts delete analyst-demo-run@<project id>.iam.gserviceaccount.com
```
