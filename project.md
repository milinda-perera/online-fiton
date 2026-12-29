# Project Specification: CPU-Based Virtual Fitting Room SaaS

**Document type:** Product and engineering project brief for AI coding agents  
**Status:** Proposed architecture; technical feasibility gates are mandatory  
**Primary objective:** Build a multi-tenant platform that lets clothing businesses digitize garments and lets shoppers view those garments fitted to a personalized 3D body.  
**Key constraint:** The initial system must run without a cloud GPU. CPU-first execution is a hard requirement.

---

## 1. Executive summary

Build a web-based, multi-tenant virtual fitting room platform. Clothing businesses manage products and digitized garment assets. Shoppers create a reusable body profile and select a garment, size, colour, and design. The platform generates or retrieves a compatible garment mesh, simulates its interaction with the shopper's body using a CPU-capable physics pipeline, and displays the result in an interactive browser viewer.

The product must distinguish two outcomes:

1. **Visual try-on:** a 3D garment is displayed on a 3D body.
2. **Fit estimation:** the system estimates tightness, looseness, clearance, and likely fit issues.

A visually plausible render is not proof of accurate fit. Fit claims must be based on measured garment/body geometry and validated algorithms. The UI must communicate uncertainty and must not promise exact fit until validated against real garments and wear tests.

### Non-negotiable constraints

- No dependency on Blender or other desktop 3D applications in production runtime.
- No requirement for NVIDIA CUDA or cloud GPU instances.
- CPU-only execution must be supported and benchmarked.
- Browser rendering may use the shopper's GPU through WebGL/WebGPU, but the server-side generation/simulation pipeline must work on CPU.
- Every service boundary must use documented, versioned, implementation-independent data contracts.
- Do not assume that two open-source projects are compatible merely because both use meshes or mention SMPL.
- Do not use assets, model weights, code, or datasets in a commercial product until their exact licenses and usage restrictions are reviewed.
- Prefer proven, maintainable components over experimental research prototypes.
- Do not implement microservices prematurely. Build a modular monolith / independently testable modules first, then deploy bounded contexts separately when justified.

---

## 2. Product goals and non-goals

### Goals

1. Let a shop create and manage a digital catalogue of garments.
2. Support garment construction data: sewing patterns, panel geometry, seam relationships, dimensions, fabric properties, and size variants.
3. Let shoppers create and reuse a body profile.
4. Generate a standardized body mesh from a body profile.
5. Convert garment construction data into a simulation-ready 3D garment.
6. Simulate garment draping and body collision using CPU resources.
7. Export a web-friendly result, preferably glTF/GLB.
8. Display the body and garment in a browser with orbit, zoom, lighting, and variant selection.
9. Cache reusable assets and completed simulations.
10. Support multiple shops with strict tenant isolation.

### Non-goals for the first release

- Photorealistic AI image generation.
- Reconstructing exact body geometry from arbitrary photographs.
- Supporting every garment category immediately.
- Supporting arbitrary garment CAD formats on day one.
- Claiming medical-grade anthropometry.
- Claiming exact fabric behaviour without measured material parameters.
- Building a new cloth physics engine from scratch before evaluating existing solvers.
- Running GPU-only models or services.

---

## 3. Core user journeys

### 3.1 Shop onboarding and garment digitization

1. Shop owner creates a shop and product.
2. Owner selects a garment category and construction template.
3. Owner supplies one or more of:
   - sewing pattern files / panel outlines;
   - garment measurements;
   - front, back, and side photographs;
   - fabric composition and physical properties;
   - colour, print, logo, and artwork assets.
4. The system validates required inputs and reports missing information.
5. Pattern/digitization pipeline creates or imports 2D panels.
6. Panels are triangulated and connected through explicit seam definitions.
7. The system creates a simulation-ready garment asset.
8. The owner previews the garment on standard test bodies and validates dimensions.
9. The product is published only after passing asset validation.

Photographs alone are insufficient to infer exact garment construction, hidden seams, dimensions, or fabric parameters. When a shop only has photographs, label the output as an estimated garment and require manual measurement/approval.

### 3.2 Shopper body profile

1. Shopper enters body measurements using guided instructions.
2. System validates units, plausible ranges, and measurement completeness.
3. Body-generation module fits a supported parametric model to the measurements.
4. System computes and stores actual measurements from the resulting mesh.
5. It compares requested measurements with mesh-derived measurements.
6. If errors exceed configured tolerances, it reports the mismatch instead of silently claiming an accurate body.
7. Shopper can save multiple profiles if desired (for example, different people in a household), with privacy controls.

### 3.3 Virtual fitting

1. Shopper selects a body profile.
2. Shopper selects a garment, size, and visual variant.
3. API checks whether a valid cached fitting exists.
4. If not, it creates an asynchronous simulation job.
5. Worker loads the normalized body and garment assets.
6. Worker runs garment placement, seam assembly if needed, cloth simulation, and collision handling.
7. Worker validates simulation output and computes fit metrics.
8. Worker stores the output mesh and report.
9. Browser loads the GLB and displays the garment on the body.
10. UI shows simulation status and fit confidence/limitations.

---

## 4. Architecture overview

### 4.1 Logical components

| Component | Responsibility | Initial implementation |
|---|---|---|
| Web storefront | Product browsing and try-on UI | React + TypeScript |
| Shop dashboard | Product, garment, size, and asset management | React + TypeScript |
| 3D viewer | Display body and fitted garment | Three.js |
| API | Auth, tenant routing, product/body/fitting endpoints | FastAPI |
| Identity and tenancy | Users, shops, roles, access policies | Managed OIDC provider or well-maintained identity service |
| Product catalogue | Product descriptions, variants, prices, availability | PostgreSQL-backed application module |
| Garment digitization | Pattern import/generation, panels, seams, materials | Python/geometry adapters; FreeSewing may be evaluated |
| Body generation | Parametric body fitting and mesh export | Anny may be evaluated, subject to asset/license/CPU validation |
| Simulation | Cloth/body interaction and fit metrics | CPU-capable solver behind an adapter; solver selection is a feasibility gate |
| Job orchestration | Asynchronous body and fitting jobs | Celery + Redis for MVP |
| Asset storage | Original and generated files | S3-compatible object storage |
| Observability | Logs, metrics, traces, job timings | OpenTelemetry + Prometheus/Grafana or managed equivalents |

### 4.2 Deployment strategy

Do not start with a large microservice fleet. Begin with a modular monolith/API plus separate worker processes. Keep module boundaries and contracts strict so modules can be extracted later.

Recommended initial deployables:

1. `api`: FastAPI application.
2. `body-worker`: CPU worker for body generation and fitting.
3. `garment-worker`: pattern and mesh preparation worker.
4. `simulation-worker`: CPU cloth simulation worker.
5. `web`: storefront and shop dashboard.
6. `postgres`: relational database.
7. `redis`: job broker/cache.
8. `object-storage`: S3 in hosted environments; local MinIO for development.

Workers can initially run on the same CPU host but must be separate processes/containers with independent concurrency limits. Avoid running CPU-heavy jobs inside API request handlers.

### 4.3 AWS-oriented deployment

A cost-conscious first hosted environment can use:

- CloudFront + S3 for static web assets.
- One modest CPU EC2 instance or ECS Fargate service for API, subject to workload.
- CPU EC2 worker instance(s) for simulation.
- RDS PostgreSQL or self-managed PostgreSQL for early development.
- ElastiCache Redis or self-managed Redis for jobs.
- S3 for body, garment, texture, and simulation files.
- CloudWatch or OpenTelemetry-compatible monitoring.

Do not assume Fargate supports the required simulation workload efficiently. Benchmark CPU time and memory first. Start with one CPU worker and queue jobs; scale horizontally only after measuring throughput. No GPU instance is required by the target architecture.

---

## 5. Critical technology selection and feasibility gates

The following are candidates, not assumed-compatible turnkey solutions. Each must pass a small integration spike before it is adopted.

### 5.1 Human body model: Anny (candidate)

Repository/project: https://github.com/naver/anny (verify current canonical repository and documentation before implementation).

Potential role:
- Parametric human body generation.
- Shape variation.
- Exportable mesh.

Risks and required checks:
- Confirm current repository, release status, installation instructions, and Python/PyTorch requirements.
- Confirm CPU inference/generation works on the target Linux environment.
- Determine exact model topology, vertex order, faces, units, coordinate axes, and mesh export support.
- Identify which body assets and weights are included and their exact licenses.
- Do not assume Anny's parameters directly correspond to chest, waist, hip, shoulder, or limb circumferences.
- Implement measurement fitting as a separate optimization module.
- Do not use SMPL/SMPL-X assets or interoperability files commercially unless the exact license explicitly permits the intended use.

**Acceptance gate:** Generate a body mesh on CPU; measure it using an independent anthropometry implementation; demonstrate that the fitting loop can reduce error for a defined measurement set; export a normalized mesh and metadata.

If Anny fails license, maintenance, or CPU feasibility checks, evaluate an alternative body model with commercially usable assets. Keep the `BodyModelAdapter` interface independent of Anny.

### 5.2 Anthropometry and measurement fitting

Implement a dedicated measurement layer rather than relying on undocumented model sliders.

Responsibilities:
- Define standardized measurement names and landmarks.
- Calculate circumferences from mesh cross-sections.
- Calculate lengths and widths using landmark pairs/planes.
- Fit model shape parameters to target measurements.
- Report per-measurement error.
- Record measurement method, units, and confidence.

Use Python numerical libraries such as NumPy and SciPy where appropriate. Avoid assuming that a single height/weight/chest/waist input uniquely determines body shape. Multiple body shapes can share the same measurements.

### 5.3 Pattern generation: FreeSewing (candidate)

Project: https://freesewing.org/

Potential role:
- Parametric sewing pattern generation.
- Pattern sizing from measurements.
- Pattern export, likely including SVG/PDF depending on design.

Required checks:
- Confirm available patterns and their garment categories.
- Confirm the pattern's measurement schema and units.
- Confirm exports expose panel outlines and relevant metadata in a machine-readable way.
- Confirm seam allowances, notches, grainlines, and seam lengths are represented or can be derived.
- Review project and individual pattern licenses.
- Verify whether the generated pattern is suitable for physical fit simulation, not merely printable sewing instructions.

**Important:** FreeSewing is a pattern generator, not a complete garment digitization system for arbitrary retail stock. Existing garments may need manufacturer CAD patterns or manual digitization.

### 5.4 Garment geometry adapter

This is a platform-owned module and a critical part of the system.

Responsibilities:
- Import panel outlines from SVG or a supported pattern format.
- Normalize units and coordinate systems.
- Preserve panel identity and grain direction.
- Triangulate each 2D panel.
- Generate UV coordinates.
- Store seam pairings and sewing direction.
- Build a simulation mesh.
- Export normalized garment assets.

Do not simply extrude a flat T-shirt outline into a 3D shirt. Garment panels need to be positioned, sewn, and draped around the body.

### 5.5 CPU cloth simulation: solver evaluation required

Do not select a solver solely because its README says “cloth simulation” or “CPU”.

Evaluate candidate solvers using the same test garment and body. Candidates may include:
- A maintained CPU-capable position-based dynamics (PBD) or extended PBD solver.
- A C++ finite-element / mass-spring / projective-dynamics implementation.
- An OpenMP-enabled contact solver, if it supports the exact cloth constraints and collision workflow required.

An OMP contact solver is only a candidate if its API, license, maintenance, and capabilities are verified. A generic deformable-contact solver is not automatically a garment simulator.

Required solver capabilities:
- Cloth triangle mesh.
- Stretch resistance.
- Shear resistance.
- Bending resistance.
- Seam constraints or sewn panel support.
- Collision detection against a static/deforming body mesh.
- Self-collision if practical; otherwise document limitations.
- Damping and gravity.
- CPU-only operation.
- Deterministic or repeatable enough behaviour for tests.
- Export of final vertex positions.

**Do not adopt Blender as a runtime dependency.** Do not make the platform depend on a GUI application.

**Acceptance gate:** Simulate one simple T-shirt on a fixed body using CPU only. Measure wall-clock time, peak RAM, collision failures, penetration depth, mesh quality, and repeatability. Compare against physical garment measurements and a reference fit where possible.

### 5.6 Browser viewer: Three.js

Project: https://threejs.org/

Use Three.js for:
- Loading GLB/glTF body and garment assets.
- Applying garment textures and colour variants.
- Orbit, zoom, and camera presets.
- Displaying front/back/side views.
- Showing measurement and fit overlays.
- Rendering on the customer's device.

The viewer is not the physics engine. Server simulation produces the fitted mesh; Three.js visualizes it. Browser GPU use is acceptable because the hard constraint applies to server-side compute.

---

## 6. Standard data contracts

This section is mandatory. All services must communicate through these contracts, not in-memory library objects or tool-specific Python classes.

Use:
- JSON for metadata and physics parameters.
- GLB/glTF 2.0 for 3D meshes and materials.
- SVG for 2D pattern panels where appropriate.
- Versioned JSON schemas for seams, measurements, and simulation configuration.

All files must declare units and coordinate conventions. Use metres internally for 3D geometry, kilograms for mass, seconds for time, and SI units for physical parameters. Convert user-entered centimetres/inches at API boundaries.

### 6.1 Global geometry conventions

- Coordinate system: right-handed.
- Up axis: Y-up internally (or select another convention once, document it, and convert at adapters).
- Length unit: metres.
- Mesh positions: float32 for runtime assets where appropriate; retain higher precision during fitting if needed.
- Every mesh asset includes a coordinate-system declaration and asset schema version.
- Body and garment must share the same world scale, orientation, and origin after normalization.
- Define a standard body pose (e.g. neutral A-pose) and document it.
- Mesh face winding, normals, and vertex indexing must be validated.
- Never assume vertex indices are interchangeable across body-model versions.

### 6.2 Body asset contract

A body service result should conceptually contain:

```json
{
  "schema_version": "1.0",
  "body_id": "body_123",
  "model": {
    "name": "model-adapter-name",
    "version": "model-version"
  },
  "geometry": {
    "format": "glb",
    "uri": "s3://bucket/bodies/body_123.glb",
    "units": "m",
    "up_axis": "Y",
    "coordinate_system": "right-handed"
  },
  "pose": "neutral_A_pose",
  "measurements": {
    "height": {"value": 1.75, "unit": "m"},
    "chest_circumference": {"value": 0.98, "unit": "m"},
    "waist_circumference": {"value": 0.84, "unit": "m"},
    "hip_circumference": {"value": 0.96, "unit": "m"}
  },
  "landmarks_uri": "s3://bucket/bodies/body_123_landmarks.json",
  "fit_quality": {
    "status": "accepted",
    "max_measurement_error_m": 0.01
  }
}
```

The values above are illustrative only. Define the full measurement dictionary and tolerances in code and schema.

### 6.3 Garment asset contract

A garment must distinguish construction from visual variants.

**Garment construction** contains:
- panel outlines;
- panel IDs;
- seam definitions;
- seam allowances where relevant;
- grain direction;
- garment measurement table;
- size/grading rules;
- physical fabric parameters;
- base triangulated mesh or pattern source.

**Visual variant** contains:
- colour;
- print/artwork;
- logos;
- texture maps;
- material appearance.

Example:

```json
{
  "schema_version": "1.0",
  "garment_id": "garment_456",
  "construction_version": "3",
  "category": "t_shirt",
  "size": "M",
  "pattern": {
    "format": "svg_panels_plus_sewing_json",
    "panels_uri": "s3://bucket/garments/456/panels/",
    "sewing_uri": "s3://bucket/garments/456/sewing.json"
  },
  "geometry": {
    "format": "glb",
    "uri": "s3://bucket/garments/456/base_mesh.glb",
    "units": "m"
  },
  "fabric": {
    "name": "cotton_jersey",
    "areal_density_kg_m2": 0.18,
    "stretch_parameters_uri": "s3://bucket/garments/456/material.json"
  },
  "visual_variant": {
    "variant_id": "navy_print_01",
    "base_colour": "#17233D",
    "texture_uri": "s3://bucket/garments/456/navy_print_01.png"
  }
}
```

Physical fabric parameters must be measured or calibrated. Do not infer accurate elasticity or bending stiffness from the label “cotton”.

### 6.4 Simulation input contract

```json
{
  "schema_version": "1.0",
  "job_id": "fit_789",
  "body_asset_uri": "s3://bucket/bodies/body_123.glb",
  "garment_asset_uri": "s3://bucket/garments/456/base_mesh.glb",
  "sewing_spec_uri": "s3://bucket/garments/456/sewing.json",
  "material_uri": "s3://bucket/garments/456/material.json",
  "simulation": {
    "gravity_m_s2": [0, -9.81, 0],
    "time_step_s": 0.01,
    "max_steps": 500,
    "self_collision": false
  }
}
```

The solver adapter may translate this neutral contract into its own internal structures. The rest of the platform must not depend on solver-specific APIs.

### 6.5 Simulation output contract

```json
{
  "schema_version": "1.0",
  "job_id": "fit_789",
  "status": "completed",
  "fitted_mesh_uri": "s3://bucket/results/fit_789.glb",
  "fit_report_uri": "s3://bucket/results/fit_789_fit_report.json",
  "metrics": {
    "max_body_penetration_m": 0.002,
    "simulation_duration_s": 12.4,
    "solver": "solver-adapter-name",
    "solver_version": "solver-version"
  }
}
```

These values are illustrative. A job must fail or be marked low-confidence if the mesh is invalid, penetration exceeds configured tolerances, or the solver does not converge.

---

## 7. Service APIs

Use REST for resource management and asynchronous job submission. Do not hold an HTTP request open while running a long simulation.

### Body service

- `POST /v1/bodies` — create profile from measurements.
- `POST /v1/bodies/{body_id}/generate` — enqueue body generation/fitting.
- `GET /v1/bodies/{body_id}` — retrieve profile and asset status.
- `GET /v1/bodies/{body_id}/measurements` — retrieve measured dimensions.
- `GET /v1/jobs/{job_id}` — retrieve generation status.

### Garment service

- `POST /v1/garments` — create garment construction.
- `POST /v1/garments/{garment_id}/patterns` — upload/import pattern.
- `POST /v1/garments/{garment_id}/digitize` — enqueue geometry preparation.
- `POST /v1/garments/{garment_id}/variants` — create visual variant.
- `GET /v1/garments/{garment_id}` — retrieve garment metadata.
- `GET /v1/garments/{garment_id}/assets` — retrieve asset manifest.

### Fitting service

- `POST /v1/fittings` — submit fitting job.
- `GET /v1/fittings/{fitting_id}` — retrieve status and result.
- `GET /v1/fittings/{fitting_id}/report` — retrieve fit metrics.
- `POST /v1/fittings/{fitting_id}/cancel` — request cancellation.

### Job states

Use a consistent state machine:

`queued → validating → processing → completed`

Failure states:
- `failed`
- `cancelled`
- `timed_out`
- `needs_review`

Include progress stage, timestamps, retry count, and a machine-readable error code.

---

## 8. Garment digitization strategy

The platform should support three input levels, but implement them in order.

### Level A: Existing sewing patterns (preferred)

Accept supported pattern files or panel outlines plus sewing relationships. This is the best path to physically meaningful construction.

### Level B: Manual garment measurements plus templates

For MVP, support one simple garment: a basic short-sleeve T-shirt. Build a parametric pattern template with a clearly defined measurement schema. Generate front, back, and sleeve panels based on the entered measurements. Validate pattern geometry before sewing.

### Level C: Photographs

Treat photo-based reconstruction as an assisted estimation workflow, not a guaranteed exact digitization feature. Require manual review and physical measurements. Do not make photo-only garment reconstruction an MVP blocker.

### Size grading

Do not assume each size is a uniformly scaled copy of another. Store per-size pattern geometry or explicit grading rules. A size M garment scaled uniformly to XL will generally not reproduce real garment construction.

### Visual designs

Keep artwork and material appearance separate from garment construction:
- one construction can have multiple colour/print variants;
- texture maps should use the garment's UV layout;
- graphic placement must account for panel seams and distortion;
- visual changes should not trigger cloth simulation if they do not change physical properties.

---

## 9. Body generation and fitting strategy

A few circumferences do not uniquely determine a person's shape. The platform must not claim exact reconstruction from insufficient measurements.

### MVP measurement set

Define a guided measurement protocol, including:
- stature;
- neck circumference;
- chest/bust circumference;
- waist circumference;
- hip circumference;
- shoulder breadth;
- back width if required;
- upper-arm circumference;
- arm length;
- inseam and outseam;
- thigh circumference.

The exact set depends on garment category. Provide illustrated instructions and measurement-quality warnings.

### Fitting algorithm

1. Initialize supported parametric body model.
2. Generate mesh from current shape parameters.
3. Calculate mesh-derived measurements using defined landmarks/planes.
4. Compute weighted error against target measurements.
5. Optimize supported shape parameters.
6. Recompute measurements and validate.
7. Save fitted mesh, model version, parameters, and error report.

If the selected model cannot match important dimensions, report the mismatch. Do not distort the mesh arbitrarily in a way that breaks topology or creates implausible geometry.

### Body-model adapter

Expose a platform interface similar to:

```python
class BodyModelAdapter:
    def generate_initial(self, profile, pose) -> BodyMesh:
        ...

    def fit_measurements(self, mesh, targets) -> BodyFitResult:
        ...

    def export(self, result, format="glb") -> AssetReference:
        ...
```

The concrete Anny integration must be isolated behind this interface.

---

## 10. CPU simulation strategy

CPU-only simulation is a product constraint, but simulation quality and runtime must be measured. Do not promise instant results until benchmarks establish it.

### Recommended approach

- Start with a low-resolution simulation mesh.
- Use a simplified collision body mesh derived from the same body surface.
- Use spatial acceleration structures (BVH/AABB trees or equivalent).
- Use a solver with stretch, shear, bending, gravity, damping, and collision constraints.
- Use OpenMP or native multithreading only if supported and beneficial.
- Run simulation as an isolated worker process with CPU and memory limits.
- Export a render mesh separately from the simulation mesh if needed.
- Cache results using stable asset/version hashes.

### CPU optimization

- Reuse generated body assets.
- Reuse garment construction assets.
- Reuse simulation results for identical inputs.
- Avoid re-simulating for colour/print-only changes.
- Use a lower mesh resolution for simulation and a higher-quality render mesh for display, with a documented mapping strategy.
- Limit concurrent simulations per worker.
- Apply timeouts and cancellation.
- Record wall time, CPU time, peak RAM, iteration count, and solver convergence.

### Simulation quality checks

- No invalid or non-finite vertices.
- No inverted/degenerate triangles beyond tolerance.
- Body penetration below configured threshold.
- Seams remain connected.
- Garment remains topologically valid.
- Simulation reaches a stable state or reports non-convergence.
- Fit report distinguishes geometric clearance from fabric pressure/tension; do not claim pressure unless the solver computes and validates it.

---

## 11. Fit analysis

The fitting service should produce understandable measurements, not just a mesh.

Initial geometric metrics:
- garment chest circumference vs body chest circumference;
- garment waist circumference vs body waist circumference;
- garment hip circumference vs body hip circumference;
- sleeve length and opening comparisons;
- body-to-garment surface clearance;
- collision/penetration regions;
- areas where garment is stretched beyond calibrated limits, if material model supports this.

Use explicit ease values:

`ease = garment_measurement - body_measurement`

Positive ease means the garment measurement is larger than the corresponding body measurement. This simple circumference comparison is useful but does not fully describe 3D fit.

Do not label a garment “comfortable” or “tight” based on circumference alone. Calibrate thresholds by garment category, material, construction, and real wear tests.

---

## 12. Database and asset storage

Use PostgreSQL for relational metadata. Use object storage for large files.

Suggested entities:
- `tenants`
- `users`
- `tenant_memberships`
- `body_profiles`
- `body_measurement_sets`
- `body_assets`
- `garments`
- `garment_constructions`
- `garment_sizes`
- `garment_variants`
- `garment_patterns`
- `fabric_materials`
- `fitting_jobs`
- `fitting_results`
- `asset_manifests`
- `audit_events`

Every tenant-owned row must include a tenant identifier and enforce tenant isolation. Use authorization checks at the service layer and consider PostgreSQL row-level security as an additional safeguard.

Store file metadata, checksums, schema versions, and object-storage keys in PostgreSQL. Do not store large GLB/SVG/texture files directly in relational rows.

---

## 13. Security, privacy, and tenancy

Body measurements and body meshes are personal data. Treat them as sensitive personal information even where local law does not classify them in a specific category.

Requirements:
- Explicit consent for body-profile creation and storage.
- Clear deletion and export workflows.
- Tenant isolation for shops and their customer data.
- Private object storage; use short-lived signed URLs.
- Encrypt traffic in transit and storage at rest.
- Never expose one shop's inventory or customer profiles to another shop.
- Do not use customer body data for model training without separate informed consent.
- Minimize retained photographs; delete originals when no longer needed unless the user explicitly chooses to retain them.
- Log access to body assets and fitting results.
- Define retention policies and account deletion behaviour.

---

## 14. Testing and validation

### Unit tests

- Unit conversions.
- Measurement calculations.
- Pattern geometry validation.
- Seam pairing validation.
- Mesh topology validation.
- Contract/schema validation.
- Tenant authorization.

### Integration tests

- Body adapter output loads in the geometry pipeline.
- Pattern generator output loads in the panel adapter.
- Garment mesh and body mesh use the same units and coordinate conventions.
- Simulation worker consumes the normalized contracts.
- Output GLB loads in Three.js.
- Simulation failures and timeouts update job state correctly.

### Golden test assets

Create a small, versioned test dataset containing:
- one neutral body mesh with known measurements;
- one basic T-shirt pattern;
- one calibrated fabric profile;
- one expected garment mesh;
- one reference simulation result.

Do not use restricted model assets in repository fixtures. Generate synthetic test geometry where possible.

### Performance benchmark

Run on a documented CPU-only machine. Record:
- CPU model and core count;
- RAM;
- operating system;
- Python/C++ compiler versions;
- mesh vertex/triangle counts;
- simulation step count;
- wall-clock time;
- peak memory;
- penetration/error metrics.

Set performance targets only after the first baseline benchmark. A proposed early target is that a simple low-resolution T-shirt simulation should complete within a practical interactive waiting window on a modest multi-core CPU, but the exact target must be established by measurement.

---

## 15. Development roadmap

### Phase 0 — Technical feasibility spikes (do this first)

Do not generate the whole SaaS application yet.

1. Verify Anny repository, asset availability, license, and CPU execution.
2. Generate one body on CPU.
3. Calculate its mesh-derived measurements independently.
4. Verify FreeSewing can produce a basic T-shirt pattern with machine-readable panel data.
5. Build a panel-to-triangle-mesh converter.
6. Evaluate at least two CPU-capable cloth solver candidates.
7. Simulate one T-shirt on one body.
8. Export GLB and load it in a minimal Three.js page.
9. Record performance and visual/physical limitations.
10. Produce a decision report: proceed, replace a component, or revise scope.

**Phase 0 exit criteria:** A repeatable CPU-only end-to-end demo with documented licenses, inputs, outputs, and benchmark results.

### Phase 1 — Single-garment MVP

- One body model.
- One garment category: basic short-sleeve T-shirt.
- One pattern template.
- A small number of sizes.
- One calibrated fabric profile.
- CPU simulation.
- GLB output.
- Basic browser viewer.

### Phase 2 — Garment management

- Shop and product CRUD.
- Pattern upload/import.
- Size variants.
- Colour and print variants.
- Asset validation.
- Product publishing workflow.

### Phase 3 — Customer profiles and fitting

- Customer body profiles.
- Measurement guidance.
- Body generation and validation.
- Asynchronous fitting jobs.
- Fit report and result caching.

### Phase 4 — Multi-tenant SaaS

- Shop membership and roles.
- Billing and quotas.
- Usage metering.
- Audit events.
- Tenant isolation.
- Operational dashboards.

### Phase 5 — Expand garment categories

Add garments one at a time:
- long-sleeve shirt;
- polo shirt;
- trousers;
- skirt;
- dress;
- jacket.

Each category needs its own pattern schema, measurement requirements, fit rules, and validation dataset.

---

## 16. Repository structure

Start as a monorepo with strict modules and separate worker entry points.

```text
virtual-fitting-platform/
├── apps/
│   ├── storefront/                 # React customer storefront
│   ├── shop-dashboard/             # React shop owner UI
│   └── viewer/                     # Three.js fitting viewer
│
├── services/
│   ├── api/                        # FastAPI application
│   ├── body/                       # Body profile and generation module
│   ├── garment/                    # Garment catalogue and digitization
│   ├── fitting/                    # Fitting job orchestration
│   └── assets/                     # Asset manifests and storage adapter
│
├── workers/
│   ├── body-worker/
│   ├── garment-worker/
│   └── simulation-worker/
│
├── engines/
│   ├── body-model-adapters/
│   │   └── anny/
│   ├── pattern-adapters/
│   │   └── freesewing/
│   ├── geometry/
│   │   ├── panel_import/
│   │   ├── triangulation/
│   │   ├── seams/
│   │   └── mesh_validation/
│   └── physics/
│       ├── solver_interface/
│       └── candidate_solvers/
│
├── contracts/
│   ├── json-schema/
│   ├── examples/
│   └── gltf-conventions.md
│
├── infrastructure/
│   ├── docker/
│   └── terraform/
│
├── docs/
│   ├── architecture/
│   ├── decisions/
│   ├── feasibility/
│   └── licenses/
│
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── golden-assets/
│   └── performance/
│
├── docker-compose.yml
└── README.md
```

---

## 17. Instructions for AI coding agents

AI agents must follow these rules:

1. Read this document fully before making changes.
2. Do not implement the entire platform in one pass.
3. Begin with Phase 0 feasibility spikes.
4. Before integrating any external project, inspect its actual source, documentation, dependencies, release status, and license.
5. Do not invent APIs or assume undocumented capabilities. Verify the real API in source/docs and record the exact version/commit.
6. Do not introduce Blender or GPU-only dependencies.
7. Do not use restricted SMPL/SMPL-X assets or weights without confirmed commercial permission.
8. Do not make service contracts depend on Anny, FreeSewing, or solver-specific classes.
9. Every generated asset must include schema version, units, coordinate system, source version, and checksum.
10. Write tests for every adapter and data contract.
11. Keep API handlers lightweight; heavy work belongs in background workers.
12. Record benchmark results rather than claiming performance without evidence.
13. Keep a `DECISIONS.md` file documenting technology choices, rejected alternatives, licensing findings, and unresolved risks.
14. If a candidate cannot satisfy the requirements, stop and report the issue with evidence; do not silently substitute a different tool.
15. Do not claim accurate garment fit until validated against physical garments and wear tests.

### First task for the coding agent

Produce a feasibility report and a minimal proof of concept, not the full application.

The report must answer:

- Can the selected body model run on CPU?
- Are its model assets commercially usable?
- Can it be fitted to explicit anthropometric measurements?
- Can the selected pattern generator export machine-readable sewing panels and seam information?
- Which CPU cloth solver supports the necessary cloth constraints and collision handling?
- Can the complete body → garment → simulation → GLB → Three.js pipeline run without Blender or a GPU?
- What are the measured runtime and peak memory on the available development machine?
- Which parts need custom implementation?

Only after these questions have evidence-backed answers should the team finalize the production technology stack.

---

## 18. Risks and honest limitations

| Risk | Mitigation |
|---|---|
| Body model does not match target measurements | Measurement optimization and explicit error report |
| Body model assets have restrictive license | Verify exact asset licenses; select a commercially usable alternative |
| Pattern generator lacks required panel metadata | Build/extend adapter or choose another pattern source |
| Solver is not a full garment simulator | Prototype seams, bending, stretch, and collision before adoption |
| CPU simulation is too slow | Coarse meshes, caching, spatial acceleration, parallelism, bounded concurrency |
| Photographs cannot recover exact garment construction | Require measurements/patterns and manual validation |
| Render looks good but fit is wrong | Compare geometric metrics with physical garments and wear tests |
| Different services use different units or axes | Strict contracts and validation at every boundary |
| Multi-tenant data leakage | Tenant-scoped authorization, tests, private storage |
| External project license is incompatible | Legal/license review before commercial integration |

---

## 19. Definition of success

The first meaningful success is not a polished SaaS dashboard.

It is a reproducible, CPU-only demonstration where:

1. A body is generated from a defined measurement profile.
2. A basic T-shirt pattern is created from defined garment measurements.
3. The pattern is converted into connected 3D panels.
4. The panels are simulated around the body without Blender.
5. The simulation completes on a normal CPU machine.
6. The resulting GLB loads in a browser.
7. The system reports measured garment/body clearances and known limitations.
8. The licenses of all included code and assets permit the intended commercial use.

Once this works, build the product and microservice deployment around the proven pipeline.
