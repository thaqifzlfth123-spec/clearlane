# Put ClearLane online: a free public demo link

Judges need a link they can open without signing in. These steps put ClearLane on **Hugging Face Spaces**, which is free, public and supports this app (Python server and live WebSockets). No command line is needed. Allow about 20 minutes the first time.

You will end up with a link like `https://YOURNAME-clearlane.hf.space`.

Each visitor gets their own demo session: the console shows a 4-letter **demo code** at the top right, and the marshal and ambulance phone pages join that code. Several judges can use the link at once without disturbing each other.

---

## 1. Make a free Hugging Face account

1. Go to https://huggingface.co/join and sign up with an email address.
2. Open the confirmation email and click the link. Spaces can't be created until the email is confirmed.

## 2. Create the Space

1. Go to https://huggingface.co/new-space
2. Fill in:
   - **Space name:** `clearlane`
   - **Select the Space SDK:** **Docker**, then the **Blank** template
   - **Space hardware:** **CPU basic · free**
   - **Visibility:** **Public** (judges must be able to open it without an account)
3. Click **Create Space**.

## 3. Upload the ClearLane files

1. Unzip `clearlane.zip` on your laptop. Open the `clearlane` folder: you should see `Dockerfile`, `README.md`, `requirements.txt` and the folders `clearlane`, `config`, `models`, `web`.
2. On your Space page, open the **Files** tab, click **+ Contribute** (or **Add file**), then **Upload files**.
3. Select everything **inside** the `clearlane` folder and drag it into the upload box: the four folders and the files `Dockerfile`, `README.md`, `requirements.txt`, `.dockerignore`.
   - **Do not upload** `.env` (it holds your secret key) or `.venv` (it is big and not needed). You can skip `docs`, `run.bat`, `run.sh` and `check_llm.bat` too.
   - Replacing the Space's own `README.md` is correct: ours starts with the settings block the Space needs (`sdk: docker`, `app_port: 8000`).
   - If the browser won't let you drag a folder, upload the files first, then repeat **Upload files** for each folder.
4. Click **Commit changes to main**.

## 4. Wait for it to build

1. Open the **App** tab. You will see **Building**. The first build takes about 3 to 6 minutes, because it installs the packages and retrains the model inside the server.
2. When the status turns **Running**, the ClearLane console appears.
3. If it says **Build error** or **Runtime error**, click **Logs**, take a screenshot, and send it over.

## 5. Get the link to give the judges

Use the direct link, which fills the whole screen without the Hugging Face page around it:

`https://YOURNAME-clearlane.hf.space`

Replace `YOURNAME` with your Hugging Face username. If your username has capital letters or dots, find the exact link on the Space page: click the **⋮** menu at the top right, choose **Embed this Space**, and copy the **Direct URL**.

**Test it the way a judge will:** open the link in a private window (Edge: Ctrl+Shift+N). It must open without any sign-in. Press step 3, then ▶ S6, and check the alert appears.

**The phones:** in the console, press **Show phones** to dock both phone views. To use a real phone, open `https://YOURNAME-clearlane.hf.space/marshal` on it and type the demo code shown in the console header (or `/crew` for the ambulance crew view). Over mobile data this shows the real measured round trip.

## 6. Turn on the Tencent LLM brief (optional but recommended)

Your key goes into the Space's secret settings, never into the uploaded files.

1. On your Space, open **Settings** and scroll to **Variables and secrets**.
2. Click **New secret**. Name: `LLM_API_KEY`. Value: your Tencent Cloud TokenHub key. Save.
3. Only if `check_llm.bat` on your laptop told you to use a different model: click **New variable**, name `LLM_MODEL`, value the model name.
4. The Space restarts by itself. Play S6 again: under the AI triage brief the card should say **Tencent Cloud LLM (…)** instead of "Template".

Judges' clicks use a few hundred tokens per alert from your Tencent credits.

## 7. Before judging

- Free Spaces **go to sleep after about 48 hours without visitors**. On the morning of the deadline, open the link yourself and wait until the console appears (up to a minute) so the judges never see the wake-up screen.
- If anything looks stuck: **Settings → Factory rebuild**.
- Submit the **direct link** (`…hf.space`) as the prototype link, together with the backup video (see `DEMO_VIDEO_SCRIPT.md`).

---

## Other options

- **Tencent Cloud Lighthouse** (uses the hackathon credits, nice for the "built on Tencent Cloud" story): create an Ubuntu instance with Docker, upload the folder, then `docker build -t clearlane .` and `docker run -d -p 80:8000 --env-file .env clearlane`. Open port 80 in the instance firewall. The link is `http://<public-ip>/`.
- **Render** or **Koyeb**: both build the same `Dockerfile` from a GitHub repository; set `LLM_API_KEY` as an environment variable in their dashboard.
