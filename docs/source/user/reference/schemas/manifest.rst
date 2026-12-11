===============
Report manifest
===============

The manifest is a JSON file declaring the producer and the artifacts
of a pipeline run. Artifact paths are relative to the manifest file.

Loading validates the manifest envelope; it does not read artifact
files. Components read artifacts through the
:doc:`artifact store <../framework/api/artifact_store>`.

Envelope
--------

.. list-table::
   :header-rows: 1

   * - Key
     - Required
     - Shape and meaning
   * - ``schema_version``
     - yes
     - The literal ``"0.5.0"``: the manifest envelope version.
       Earlier versions are not read; regenerate them with
       ``workflow-coda verify``.
   * - ``producer``
     - yes
     - Object identifying the producing workflow or application.
   * - ``dimensions``
     - yes
     - Object mapping dimension names to ordered, non-empty lists of
       value/token bindings. An empty catalog must be written as
       ``{}``; omission and ``null`` are invalid.
   * - ``artifacts``
     - yes
     - List of artifact declarations, in declaration order. May be
       empty. Artifact ids and types must each be unique.

Unknown model keys are rejected. The manifest version also gates
plugins: a plugin is available only for manifest versions it declares
support for.

Producer
--------

.. list-table::
   :header-rows: 1

   * - Key
     - Required
     - Shape and meaning
   * - ``name``
     - yes
     - Non-empty string identifying the producer.
   * - ``version``
     - yes
     - Non-empty string identifying the producer's version.
   * - ``run_id``
     - no
     - Non-empty string identifying a run.

Dimension catalog
-----------------

The dimension catalog records the original values and address tokens
that report states can consume. Dimension names match
``[a-z][a-z0-9_-]*``.

Each dimension contains a non-empty ordered list of bindings:

.. list-table::
   :header-rows: 1

   * - Binding key
     - Required
     - Shape and meaning
   * - ``value``
     - yes
     - Visible-text string containing the original source value.
       Used for panel headings and read-time selection.
   * - ``token``
     - yes
     - Visible-text string containing the recorded address token.
       Used by bare and ``.token`` report placeholders.

Values and tokens must each be unique within a dimension. Unknown
binding keys are rejected. Case, whitespace, and order are preserved;
the report builder does not normalize values or recompute tokens.

For example:

.. code-block:: json

   {
     "sample": [
       {"value": "Sample B", "token": "sample-b"},
       {"value": "Sample A", "token": "sample-a"}
     ]
   }

A layout states node with ``dimension: sample`` and no explicit
``axis`` uses these bindings in this order.
``{sample}`` and ``{sample.token}`` select the token;
``{sample.value}`` selects the original value.

The catalog does not replace artifact declarations or guarantee that
an artifact exists, is complete, or can be read. It provides bindings
for templates; components still address concrete artifact types
through the artifact store. Catalog lookup does not discover files
or derive values from artifact-type strings.

A layout may select and reorder catalog entries with an explicit
axis, but must retain each selected value's recorded token. See
:doc:`layout`.

Token uniqueness is scoped to each dimension. Different dimensions
may use the same token.

A token is a substitution fragment, not necessarily a valid
standalone artifact identifier. For example, ``token: "1"`` is
valid. The complete address produced by a template must satisfy the
artifact grammar.

Artifacts
---------

.. list-table::
   :header-rows: 1

   * - Key
     - Required
     - Shape and meaning
   * - ``id``
     - yes
     - Unique identifier matching ``[a-z][a-z0-9_-]*``.
   * - ``type``
     - yes
     - Unique namespaced type: at least two dot-separated
       ``[a-z][a-z0-9_-]*`` segments. Components address artifacts
       by type.
   * - ``schema_version``
     - yes
     - Non-empty string identifying the artifact's content schema
       version. This is distinct from the manifest envelope version.
   * - ``path``
     - yes
     - Path relative to the manifest file, using forward slashes.
       Absolute paths and ``..`` segments are not permitted.
   * - ``format``
     - yes
     - ``json``, ``txt``, ``bytes``, or a namespaced format such as
       ``core.tabular``. A namespaced format's grammar belongs to its
       plugin.
   * - ``status``
     - yes
     - ``complete``, ``partial``, ``failed``, or ``missing``.
   * - ``module_id``
     - no
     - Non-empty string identifying the workflow module that produced
       this artifact. Multiple artifacts may share a module identifier.
   * - ``sha256``
     - no
     - SHA-256 checksum as 64 lowercase hexadecimal characters. The
       store checks it when present.
   * - ``verification``
     - no
     - Object carrying the verifier's account of what was checked, or
       why verification failed. The framework transports it without
       interpreting its format-specific fields.

Module identifiers are attribution, not artifact lookup keys. Artifact
ids and types must remain unique across the entire manifest, including
artifacts produced by different modules.
On verification reruns, omitted module attribution preserves an existing
value. A supplied module may annotate an unattributed artifact, but a
different explicit module cannot silently replace existing attribution.

Only ``complete`` artifacts are eligible for reading. A ``complete``
status alone does not guarantee that the file exists or that its
content is valid. Other statuses describe outputs a run declared but
did not fully produce; a component's unavailable outcome is handled
by the layout's ``on_unavailable`` policy.

Verification records
--------------------

``workflow-coda verify`` records the format and status of its
verification. Successful records carry ``status: "ok"`` and may add
format-specific information, such as ``keys_checked`` for ``json`` or
``sep``, ``header``, and ``rows`` for ``core.tabular``. Failed records
carry ``status: "failed"`` and a ``message``.

The record is opaque to the framework. A hand-written declaration may
omit it. See :doc:`verification-spec` for the input to spec-mode
verification.

Combination
-----------

``workflow-coda combine`` merges existing manifests describing the
same producer and run. It preserves declaration fields and opaque
verification records, changing artifact paths only to rebase them
relative to the destination.

Identical declarations deduplicate after rebasing; repeated ids or
types with different declarations fail. Module attribution does not
relax the manifest-wide uniqueness rules.

Dimension catalogs merge as a first-seen ordered union of recorded
value/token bindings. Conflicting bindings fail; values and tokens are
not normalized or regenerated. Catalog entries remain independently of
whether an artifact declaration is retained.

Complete artifacts are checked for existence and declared checksum
integrity, without parsing contents. Non-complete declarations remain
without artifact reads. See :doc:`../cli` for policies and containment
rules, and :doc:`../../how-to/producing-manifests` for workflow examples.

Loading
-------

The manifest loader reads strict UTF-8, rejects a byte-order mark,
parses JSON, and validates the envelope. An unsupported schema version
fails before envelope validation. Errors identify the manifest path;
JSON parse errors include a line and column. See the
:doc:`manifest API <../framework/api/manifest>`.

Example
-------

.. code-block:: json

   {
     "schema_version": "0.5.0",
     "producer": {
       "name": "seq-pipeline",
       "version": "1.4.0",
       "run_id": "run-42"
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
         "verification": {
           "format": "json",
           "status": "ok",
           "keys_checked": ["depth"]
         }
       }
     ]
   }
