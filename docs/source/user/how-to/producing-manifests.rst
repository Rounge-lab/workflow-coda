===========================================
Producing manifests from a workflow manager
===========================================

You run the pipeline.  Somewhere downstream, ``workflow-coda`` will turn the
pipeline's outputs into a report page (:doc:`report-authoring`).  The contract
between the pipeline and ``workflow-coda build`` is the *report manifest* — a
small JSON file declaring who produced the artifacts and where each file lives
with its claimed shape and status.  ``workflow-coda build`` reads that file and
nothing else. Producing it happens during the pipeline run and can be aided by
``workflow-coda verify``.

You can either write the manifest file by hand — the grammar is documented in
:doc:`../reference/schemas/index`, or you can employ ``workflow-coda
verify``, which reads each artifact file, checks it under its declared format,
and writes the manifest carrying a SHA-256 checksum of exactly the bytes it
checked, and the record of exactly what the check was.

One artifact, one command
-------------------------

The fastest path is to use ``workflow-coda verify``'s *flags mode*: one file,
one command.  The four identity flags declare what the manifest will record
about the file; the producer flags name the pipeline, and are required because
the manifest does not exist yet::

   $ workflow-coda verify manifest.json outputs/sample_metrics.json \
       --id sample_metrics \
       --type org.example.sample_metrics \
       --format json \
       --schema-version 1.0 \
       --module-id qc-module \
       --producer-name seq-pipeline \
       --producer-version 1.4.0

The run verifies the file and prints its summary on stdout::

   created manifest.json (producer seq-pipeline 1.4.0) — verified and appended artifact sample_metrics

and the manifest it wrote:

.. code-block:: json

   {
     "schema_version": "0.5.0",
     "producer": {
       "name": "seq-pipeline",
       "version": "1.4.0",
       "run_id": null
     },
     "dimensions": {},
     "artifacts": [
       {
         "id": "sample_metrics",
         "type": "org.example.sample_metrics",
         "schema_version": "1.0",
         "path": "outputs/sample_metrics.json",
         "format": "json",
         "status": "complete",
         "module_id": "qc-module",
         "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
         "verification": {
           "format": "json",
           "status": "ok"
         }
       }
     ]
   }

The producer identifies the pipeline and optionally its run. Module
attribution belongs to individual artifact declarations: several modules
may contribute to one manifest, and several artifacts may share a
``module_id``. With ``workflow-coda verify``, ``--module-id`` supplies that
attribution for the artifact being verified, or for spec artifacts that
omit it. Explicit CLI and spec module declarations must agree.

Two details worth noticing.  The checksum is of exactly the bytes the verifier
checked, computed by the command.  The writer emits every field: optional
and unset options become ``null`` (whereas a hand-written manifest may omit
them).  Passing ``--criteria keys=depth,rate`` would gain the record
``"keys_checked": ["depth", "rate"]``.

Many artifacts: the spec
------------------------

A pipeline typically produces many files, and ``workflow-coda verify`` can
verify them all with just one command.  *Spec mode* reads a small YAML file (the
spec) declaring the run's producer and one block per artifact.  Put it beside
the outputs: every ``file:`` path resolves against the spec's own directory.

.. code-block:: yaml

   # spec.yaml — the pipeline's declaration of its outputs
   producer:
     name: seq-pipeline
     version: "1.4.0"

   artifacts:
     - file: outputs/sample_metrics.json
       id: sample_metrics
       type: org.example.sample_metrics
       format: json
       schema_version: "1.0"
       criteria:
         keys:
           - depth
           - rate

     - file: outputs/reads_per_contig.tsv
       id: reads_per_contig
       type: org.example.reads_per_contig
       format: core.tabular
       schema_version: "1.0"
       criteria:
         sep: "\t"
         header: true
         columns:
           - contig
           - reads
         min_rows: 4

.. code-block:: console

   $ workflow-coda verify manifest.json --spec spec.yaml
   created manifest.json (producer seq-pipeline 1.4.0) — verified 2 artifacts — appended 2, updated 0

The spec is a hand-authored file and gets checked by ``workflow-coda`` when the
command is executed: duplicate keys are rejected naming the key and its line,
unknown keys are rejected, and a spec declaring no artifacts is considered an
authoring mistake.

.. _families-for-each:

Families of artifacts: ``for_each``
-----------------------------------

A pipeline rarely produces single-file outputs. QC files may be
produced in batches, or one results table may be produced per sample.
The spec's ``for_each`` block describes such a family with a dimension
name, such as ``batch`` or ``sample_id``, and a source that discovers
its values.

Spec loading expands the family into concrete artifact declarations
and records its original values and address tokens in a generated
dimension catalog. It does not retain an executable ``for_each``
template. Families have three source shapes:

.. code-block:: yaml

   # Pre-determined values
   - for_each: {dimension: batch, values: [b1, b2, b3]}
     file: "qc/{batch}.json"
     id: "qc-{batch}"
     type: "org.example.qc-{batch}"
     format: json
     schema_version: "1.0"

   # Values derived from a sample sheet
   - for_each:
       dimension: sample_id
       samplesheet: {file: samples.csv, column: sample, sep: ","}
     file: "tables/{sample_id}.tsv"
     id: "table-{sample_id}"
     type: "org.example.table-{sample_id}"
     format: core.tabular
     schema_version: "1.0"

   # Values derived through file glob
   - for_each: {dimension: sample_id, glob: "tables/{sample_id}.tsv"}
     id: "table-{sample_id}"
     type: "org.example.table-{sample_id}"
     format: core.tabular
     schema_version: "1.0"

The house shape follows the sources.  ``file:`` is required with
``values`` and ``samplesheet``, and forbidden with ``glob`` (the
glob is its own path provider).  The glob carries exactly one
placeholder, the block's own ``{dimension}``; the rest of the
pattern is the file's literal shape.  The samplesheet is a small
mapping (``file``, ``column``, and an optional ``sep``).

Each source supplies a deterministic order. Explicit ``values`` remain
in written order. Samplesheet values remain in row order. Glob values
use natural order, such as ``s2`` before ``s10``.

Families sharing a dimension contribute a first-seen ordered union
of value/token bindings. For example, sanitized families discovering
``[S2, S1]`` and ``[S1, S3]`` contribute values ``[S2, S1, S3]`` with
tokens ``[s2, s1, s3]``. An identical repeated binding appears once
in the catalog; the concrete artifact families still expand
independently.

Within one dimension, a value cannot acquire different tokens, and
different values cannot share a token. Either conflict refuses spec
loading, even when the concrete artifact ids and types are unique.

A family that discovers no values (an empty list, an empty
column, a glob matching nothing) aborts at spec load with the
source named, whatever ``--on-failure`` says: an empty family
declares no artifacts, and there is nothing yet to record.  A
family *member* whose file is missing is different: that is the
artifact's own fact, recordable under ``write`` exactly like any
other missing output.  And on rerun a family behaves like any
block: each member updates in place, its position in the manifest
remain preserved.

Names and addresses: ``sanitize``
---------------------------------

Sample names may be end-user provided data. In some cases, this could cause
issues for ``workflow-coda``. ``id:`` and ``type:`` are *addresses* and must fit
their ``workflow-coda`` grammar.  Add the samplesheet family to the spec:

.. code-block:: yaml

   - for_each:
       dimension: sample_id
       samplesheet: {file: samples.csv, column: sample, sep: ","}
     file: "tables/{sample_id}.tsv"
     id: "table-{sample_id}"
     type: "org.example.table-{sample_id}"
     format: core.tabular
     schema_version: "1.0"

with a sheet carrying capitalized names:

.. code-block:: text

   sample
   S-1
   S-2

The run refuses at spec load (before any artifact is verified) with the teaching
on stderr and exit 1:

.. code-block:: text

   spec.yaml: the value 'S-1' for dimension 'sample_id' does not fit the artifact id grammar — ids and types are addresses, never display names; pass 'sanitize: true' to use its slug ('s-1'), or fix the value in its source

You can let ``workflow-coda`` automatically reformat these values to match the
required grammar.  Add ``sanitize: true`` to the block and rerun:

.. code-block:: console

   $ workflow-coda verify manifest.json --spec spec.yaml
   verified 4 artifacts — appended 2, updated 2 in manifest.json

The two family members were appended; the spec's earlier artifacts
updated in place.  The manifest carries each member with the raw
name on the disk side and the re-formatted slug on the address side:

.. code-block:: json

   {
     "id": "table-s-1",
     "type": "org.example.table-s-1",
     "schema_version": "1.0",
     "path": "tables/S-1.tsv",
     "format": "core.tabular",
     "status": "complete",
     "sha256": "3c990b8f5f4e2a7d6b1c8e4f9a2b5d7c1e6f3a8b4d9c2e7f1a6b5d8c3e9f2a4b7",
     "verification": {
       "format": "core.tabular",
       "status": "ok",
       "sep": "\t",
       "header": true,
       "rows": 12
     }
   }

``sanitize: true`` substitutes the slug into ``id`` and ``type`` only.
The slug is lowercase; every run of characters outside
``[a-z0-9_-]`` becomes one hyphen; edge hyphens are removed; and a
result not starting with a lowercase letter gains an ``s-`` prefix.
A value that produces an empty slug is rejected.

File paths, criteria, and per-artifact ``module_id`` templates retain
the raw source value. The generated dimension catalog also preserves
both forms:

.. code-block:: json

   {
     "sample_id": [
       {"value": "S-1", "token": "s-1"},
       {"value": "S-2", "token": "s-2"}
     ]
   }

This is the catalog's shape, not an additional field accepted in
verification YAML. Spec loading generates it from families.

Report states can display ``{sample_id.value}`` while addressing
``org.example.table-{sample_id.token}``. Bare ``{sample_id}`` selects
the recorded token in report states. Verification templates retain
their separate language and accept only bare placeholders.

Values that produce colliding artifact identities refuse spec loading,
for example ``S-1`` and ``s-1`` under ``sanitize: true``. Catalog
binding conflicts are rejected separately, including conflicts across
families with otherwise unique artifact identities.

The report addresses each concrete artifact by its declared type,
either directly or through a states template using its recorded
dimension token. See :doc:`report-authoring` and the
:doc:`verification spec reference <../reference/schemas/verification-spec>`.

What to check: criteria
-----------------------

Criteria are the pipeline's promises about content, and each format's verifier
owns its own vocabulary:

.. list-table::
   :header-rows: 1
   :widths: 14 86

   * - Format
     - Criteria
   * - ``json``
     - ``keys`` (the top-level keys that must be present).
   * - ``core.tabular``
     - ``sep`` (single character, tab by default), ``header``
       (boolean, true by default), ``columns`` (header names that
       must be present), ``min_rows`` (data rows, the header
       excluded).
   * - ``txt``, ``bytes``
     - None (the formats claim UTF-8 text and raw existence, and
       anything else is refused).

``json``, ``txt``, and ``bytes`` ship with the framework; ``core.tabular`` is
part of the core plugin; other installed plugins may claim more.  In the spec,
criteria are typed YAML — lists, booleans, integers.  From flags mode, each
``--criteria KEY=VALUE`` is one string, and the comma grammar belongs to the
verifier: ``--criteria keys=depth,rate`` means the single value
``depth,rate``.

A criterion the format does not know, or a value it refuses, is
a verification failure: by default (``--on-failure fail``)
``workflow-coda verify`` aborts the run, if ``--on-failure write`` is used, the
failure is recorded in the manifest file and the artifact's ``status`` is set to
``failed``.  A format no loaded plugin offers is different: the artifact was
never checked, so there is nothing to record. In this case the run aborts,
naming the available formats, regardless of the ``--on-failure`` option.

Reruns, updates, and one run
----------------------------

Pipelines rerun, and ``verify`` is built for it.  Run the same command again and
each artifact *updates in place*, position preserved, checksum and record
refreshed:

.. code-block:: console

   $ workflow-coda verify manifest.json --spec spec.yaml
   verified 2 artifacts — appended 0, updated 2 in manifest.json

A rerun that produces a new artifact appends it and the summary counts both
(``appended 1, updated 1``).  Two authoring mistakes are taught instead of
guessed: reusing an id with a different type, and introducing a new id for a
type another artifact already carries. The report framework resolves artifacts
by type, and either mistake leaves that resolution ambiguous.

One manifest describes a single run of a specific pipeline. It is not meant as a
running log of everything the pipeline ever produced. On update the producer
flags are optional: omit them and the manifest keeps what it records, pass them
and they must repeat exactly what it records. A mismatched ``--run-id`` is
refused with both runs named, since a new run should produce a new manifest. The
The spec has no run ID field, but ``--run-id`` is available in both
flags and spec mode. Supply it when creating a manifest to record the
run identity. On update, omission retains the recorded value; a supplied
value must match, including when the resident run ID is absent.

When verification fails
-----------------------

A verification can fail for the artifact's own reasons: the file is missing or
the content does not keep its promise.  What happens then is the
``--on-failure`` toggle.

``fail`` (the default) aborts the run with the teaching error on stderr and
writes nothing.  In spec mode every artifact is still attempted, and the
failures are raised together, one line each.  If this happens: fix the pipeline,
rerun, and the manifest stays untouched until a clean pass writes it.

``write`` treats the failure as a fact of the run and records it: the
declaration lands with status ``failed``, the teaching in its ``verification``
record, and no checksum:

.. code-block:: json

   {
     "id": "reads_per_contig",
     "type": "org.example.reads_per_contig",
     "schema_version": "1.0",
     "path": "outputs/reads_per_contig.tsv",
     "format": "core.tabular",
     "status": "failed",
     "sha256": null,
     "verification": {
       "format": "core.tabular",
       "status": "failed",
       "message": "core.tabular verification: the criteria requires at least 4 data rows, but the artifact carries 2"
     }
   }

The command still exits ``0``, printing one warning line per failure on stderr::

   artifact reads_per_contig recorded as failed: core.tabular verification: the criteria requires at least 4 data rows, but the artifact carries 2

A missing output file is a recordable verification failure, which is what
``write`` is for.  To the report, a failed artifact is expected missing data:
the store reports it unavailable, and the report author's ``on_unavailable``
policy decides how it shows in the report (a notice card, by default).

Wiring it into the workflow
---------------------------

For a single verification stage, make ``verify`` the pipeline's last
rule, when every output is in place. For independently verified stages,
use a final ``combine`` rule as described below.

The exit codes are designed for the workflow manager's ``if``:

``0``
   The manifest is written; under ``--on-failure write``, even with failures
   recorded — that is the point: a partial run is a success that tells the
   truth.

``1``
   The inputs or the environment need fixing; the teaching is on stderr and
   nothing was written.

``2``
   The command line itself is wrong: fix the rule, not the pipeline.

An example Snakemake rule:

.. code-block:: python

   rule manifest:
       input:
           "outputs/sample_metrics.json",
           "outputs/reads_per_contig.tsv",
       output:
           "manifest.json",
       shell:
           "workflow-coda verify {output} --spec spec.yaml"

Combining independent stage manifests
-------------------------------------

A workflow may verify outputs independently in several stages rather
than having every stage update a shared manifest. Give each stage its
own manifest, then combine them in a final rule.

For example, keep this bundle structure:

.. code-block:: text

   run/
     stages/
       qc/
         spec.yaml
         manifest.json
         outputs/
       results/
         spec.yaml
         manifest.json
         outputs/
     layout.yaml

Both specs declare the same producer name and version. Establish the
same run ID when creating each stage manifest:

.. code-block:: console

   $ workflow-coda verify run/stages/qc/manifest.json \
       --spec run/stages/qc/spec.yaml --run-id run-42
   $ workflow-coda verify run/stages/results/manifest.json \
       --spec run/stages/results/spec.yaml --run-id run-42
   $ workflow-coda combine run/manifest.json \
       run/stages/qc/manifest.json run/stages/results/manifest.json \
       --on-missing fail
   $ workflow-coda build run/manifest.json run/layout.yaml \
       -o run/report.html

Combination rebases artifact paths beneath ``run/`` without moving
files. For example, ``outputs/metrics.json`` in the QC manifest becomes
``stages/qc/outputs/metrics.json`` in the combined manifest.

Choose a destination at a common ancestor of all declared artifact
locations. Every location must also remain inside its own source
manifest directory after symbolic-link resolution. These rules apply
even to failed declarations and missing artifacts.

Use ``--on-missing fail`` when every named stage must have produced a
manifest. For deliberately optional stages, the default ``notice``
warns and omits missing manifests; ``skip`` omits them silently.
Malformed or unreadable existing manifests always fail.

The separate ``--on-missing-artifact`` policy governs missing complete
outputs. Its default is ``fail``; ``skip`` warns and removes those
declarations. It does not suppress checksum or read failures.
Declarations already marked ``partial``, ``failed``, or ``missing``
remain, with their verification records unchanged.

Combination is not another verification pass. It checks complete
artifacts for existence and declared checksum integrity, but never
parses their content. It merges recorded dimension bindings without
recomputing tokens, and retains those bindings independently of
artifact availability.

Repeated declarations deduplicate only when every field agrees after
path rebasing. Conflicting ids, types, or dimension bindings fail;
there is no last-input-wins behavior. All producer fields must agree
exactly, including the presence or absence of a run ID.

An example final Snakemake rule:

.. code-block:: python

   rule combined_manifest:
       input:
           "run/stages/qc/manifest.json",
           "run/stages/results/manifest.json",
       output:
           "run/manifest.json",
       shell:
           "workflow-coda combine {output:q} {input:q} --on-missing fail"

The destination is replaced atomically after all checks succeed.
Combination refuses an empty retained artifact list and never overwrites
an input manifest. See :doc:`../reference/cli` for the full policy,
path, and exit-code contracts.

Handing over the manifest
-------------------------

The manifest records paths relative to itself. This way ``manifest.json`` and
the artifacts it declares become portable as one tree.  From there the page can
be constructed with the declared artifacts. The layout, the theme, the tabs
(:doc:`report-authoring`) meet your manifest at ``workflow-coda build``
(:doc:`../reference/cli`).  The end-to-end story is the :doc:`hello
report tutorial <../tutorials/hello-report>`. The exact grammar of every file is
documented at :doc:`../reference/schemas/index`.
