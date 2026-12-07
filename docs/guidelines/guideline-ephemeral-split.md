# Guideline: ephemeral-split

## 1. Purpose

Split project file-writing into a committed `.agents/` tree and an ephemeral
`.ephemeral/` tree.

## 2. Default classes

The fenced block below is the source of truth for doc-parity.

```yaml
# ephemeral-default-classes-v1
version: 1.0.0
classes:
- id: tester_results_dated_md
  class: durable
  description: Dated verdict reports are the receipt class.
- id: tester_results_sonic_md
  class: durable
  description: Sonic results reports are durable verdicts.
- id: tester_results_nonmd
  class: ephemeral
  description: Non-markdown result artifacts are regenerable.
- id: tester_results_raw
  class: ephemeral
  description: Raw result output is regenerable.
- id: tester_results_assets
  class: ephemeral
  description: Result assets are regenerable.
- id: tester_results_evidence
  class: ephemeral
  description: Result evidence is regenerable.
- id: tester_results_dated_dir
  class: ephemeral
  description: Dated run directories are regenerable.
- id: tester_evidence
  class: ephemeral
  description: Tester evidence is regenerable.
- id: tester_lessons
  class: durable
  description: Tester lessons are durable.
- id: tester_packs
  class: durable
  description: Pack registry is durable.
- id: tester_harness_py
  class: durable
  description: Harness test code is durable.
- id: tester_harness_rawout
  class: ephemeral
  description: Harness raw output is regenerable.
- id: tester_harness_out
  class: ephemeral
  description: Harness output files are regenerable.
- id: tester_skills
  class: durable
  description: Tester skills are durable.
- id: tester_quarantine
  class: durable
  description: Quarantine notes are durable.
- id: tester_mock_tests
  class: durable
  description: Mock test notes are durable.
- id: tester_readme
  class: durable
  description: Tester readme is durable.
- id: tester_rules
  class: durable
  description: Tester rules are durable.
- id: tester_mutation
  class: durable
  description: Mutation artifacts are durable.
- id: shared_planning_all
  class: durable
  description: Whole planning subtree is served and durable.
- id: shared_context
  class: durable
  description: Shared context is durable.
- id: shared_conventions
  class: durable
  description: Shared conventions are durable.
- id: shared_working
  class: ephemeral
  description: Working scratch is ephemeral.
- id: shared_metrics_toolcats
  class: durable
  description: Tool categories are durable by necessity.
- id: shared_metrics_pokcap
  class: durable
  description: POK metadata cap notes are durable.
- id: shared_handoff
  class: ephemeral
  description: Handoff artifacts are ephemeral.
- id: shared_ensemble_reviews
  class: ephemeral
  description: Ensemble reviews are ephemeral.
- id: shared_incident
  class: durable
  description: Incident reports are durable.
- id: shared_analysis
  class: durable
  description: Analysis reports are durable.
- id: shared_writing_block
  class: durable
  description: Writing block is durable.
- id: shared_tasks_job_inv
  class: durable
  description: Job investigation notes are durable.
- id: shared_job_system_review
  class: durable
  description: Job system review is durable.
- id: approver_all
  class: durable
  description: Approver artifacts are durable.
- id: coder_results
  class: ephemeral
  description: Coder results are ephemeral.
- id: reviewer_results_dated
  class: durable
  description: Reviewer dated reports are durable.
- id: reviewer_memory
  class: ephemeral
  description: Reviewer memory is ephemeral.
- id: tidier_notes
  class: durable
  description: Tidier notes are durable.
- id: tidier_scratch
  class: ephemeral
  description: Tidier scratch is ephemeral.
- id: designer_specs
  class: durable
  description: Designer specs are durable.
- id: devops_results
  class: ephemeral
  description: Devops results are ephemeral.
- id: worker_probes
  class: ephemeral
  description: Worker probes are ephemeral.
- id: project_skills
  class: durable
  description: Project skills are durable.
- id: any_log
  class: ephemeral
  description: Log files are ephemeral.
- id: any_junit
  class: ephemeral
  description: JUnit XML is ephemeral.
- id: any_coverage
  class: ephemeral
  description: Coverage output is ephemeral.
- id: planning_nonmd_data
  class: durable
  description: Planning non-md data stays durable pending review.
- id: planning_impl_research
  class: durable
  description: Plan-adjacent content stays durable pending review.
- id: planning_other_deeper
  class: durable
  description: Other planning deeper content stays durable pending review.
- id: pok_metadata_cap
  class: durable
  description: POK metadata cap notes stay durable pending review.
- id: oversized_reports
  class: durable
  description: Oversized reports stay durable pending review.
```

## 3. Kill switches

ENSEMBLE_EPHEMERAL_REDIRECT controls redirect/reconciler only; the gate stays
enforcing for every value.
