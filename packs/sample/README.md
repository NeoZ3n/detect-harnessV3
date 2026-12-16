# Editorial handoff

This example uses the same module importer as any local skill. It needs no code,
external tools or credentials for the local workflow.

## Install the example

1. Open **Modules → Import skill → Choose a folder**. Select the entire
   `packs/sample` folder so the importer finds `SKILL.md`, `module.yaml` and
   `references/desk-guide.md`. The importer ignores this README.
2. Review the files and generated tab. Choose **Validate and run a trial**.
   This previews the form with synthetic data and a local worksheet.
3. Check the permission summary, confirm your review and choose **Install skill**.
   The **Editorial handoff** tab opens in the workspace.

## Try a fictional handoff

Paste this into **Production notes**.

> Gallery weekend guide. Copy edited and headline approved.
> The gallery flyer says “doors at 18:00” and the venue calendar says
> “doors at 19:00”. Noor will confirm the time with the gallery by 14:00 BST.
> The photographer has yet to approve the cover image. The desk editor will
> decide whether to publish at 16:00 BST.

Enter `Prioritize the publication blockers` in **Next-shift focus**, select
`references/desk-guide.md` and choose **Prepare worksheet**.

The local worksheet organizes your input for manual editing. A useful handoff
would recommend **Hold**, show both door times, give Noor the confirmation
task and mark image approval follow-up as unassigned. The desk editor owns the
publication decision.

For a model-written draft, first configure a provider and grant this module
access in **Connections**. Choose **Preview skill request** and review the
masked text, provider and maximum cost before approving any send. The optional
model call is separate from the local trial.

Edit the draft and choose **Approve and save** to keep a document in
**Artifacts**, or **Export draft** for a local Markdown copy. Neither action
publishes the story.
