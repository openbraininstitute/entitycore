# SpikeReportFile entity

- Status: Draft
- Date: 2026-12-07
- Author: @ilkilic
- Issues:
- Pull requests:

## Context

Users want to replay their own spikes in a circuit simulation, instead of spikes that obi-one generates (Poisson, synchronous, ...). The spikes come as a SONATA spike file, the same format the generated spike files and the simulation outputs use. The file must be uploaded once, linked to the circuit it was made for, and selected as the input of a stimulus block.

No entity fits today. `GenericDataset` has no circuit, isn't meant as workflow input, and holds a directory. `SimulationResult` needs a simulation that ran. Spike files on a `Simulation` (label `replay_spikes`) are a copy made for that simulation, not an input users can pick.

## Decision

### Entity

`SpikeReportFile`, an `Entity` with a name, a description and full-text search, shaped like `SimulatableExtracellularRecordingArray`:

```python
class SpikeReportFile(Entity, NameDescriptionVectorMixin):
    __tablename__ = EntityType.spike_report_file.value
    id: Mapped[uuid.UUID] = mapped_column(ForeignKey("entity.id"), primary_key=True)
    circuit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("circuit.id"), index=True)
    node_populations: Mapped[list[NodePopulationSpikes]] = mapped_column(JSONB)
    t_start: Mapped[float]       # first spike, ms
    t_end: Mapped[float]         # last spike, ms
    number_spikes: Mapped[int] = mapped_column(BigInteger)  # total, all populations
```

Each item of `node_populations` holds a population's `name`, `number_spikes` and `number_spiking_nodes` (distinct node ids with at least one spike). One list keeps the names next to their counts, so they can't drift apart.

The metadata describes the whole file, so it is an upper bound for any part of it a simulation replays (e.g. a time window, or some of the populations). Clients use it to show and filter files, and to warn or refuse before downloading one, for example when the spikes can't fit in memory: every rank of a NEURODAMUS simulation reads all the replayed spikes. Sizing a simulation still comes from the spike file written for it (`replay_spikes` on the `Simulation`). So the metadata doesn't need to be exact, but it must not undercount. It is read from the file by whoever creates the entity, and entitycore doesn't check it against the file.

The create schema requires at least one population, with non-empty and distinct names, non-negative counts, no more spiking nodes than spikes in a population, a total equal to the sum of the populations, finite times and `t_start <= t_end`.

The circuit and the metadata describe the file, so the user update doesn't accept them: a different file or circuit means a new entity. The admin update keeps them, to fix data.

As for the electrode arrays, a private spike report file can only refer to a circuit of its own project or to a public one.

Standard entity routes at `/spike-report-file`, with a filter on `circuit_id`.

### Assets

| Label | Kind | Content type | Purpose |
|---|---|---|---|
| `spike_report` | file | `application/x-hdf5` | SONATA spike file, with the spikes of one or more node populations |

The label is the one of the spike file of a `SimulationResult`, as the content is the same.

The entity holds at most one `spike_report` asset, and users can't delete it. A user who uploaded the wrong file deletes the entity and creates a new one; admins can still delete the asset. This keeps the file and its metadata consistent, and the same entity always replays the same spikes. Two optional fields of `LabelRequirements` express these rules, so other labels can opt in:

| Field | Default | Effect |
|---|---|---|
| `is_unique` | `False` | A second asset with the label on the same entity gets 409 `ASSET_DUPLICATED`. The upload locks the entity row, so two concurrent uploads can't both pass. |
| `is_deletable` | `True` | With `False`, the user route answers 409 `ASSET_NOT_DELETABLE`, unless the asset is still `uploading`: an unfinished multipart upload can always be deleted, so it doesn't hold the label forever. The admin route and the deletion of the entity still remove the asset. |

## Alternatives considered

- **`GenericDataset`.** No circuit to filter on, not meant as workflow input, and a directory asset leaves the file to replay ambiguous.
- **A new asset label.** The file is a SONATA spike report like the one of a simulation result, so a second label for the same content adds nothing.
- **Linking the entity to the simulations that replay it, and staging it when they run** (as for the electrode arrays). A stimulus can replay part of the file (a time window) at several times, so the file a simulation replays differs from the uploaded one. obi-one writes that file when it generates the simulation and stores it on the `Simulation` as `replay_spikes`, as for generated spikes. No link is needed.

## Consequences

- New table `spike_report_file` and a new `entitytype` value. No change to existing tables.
- Users can't fix a wrong upload in place: they delete the entity and register the file again.
- The metadata is only as correct as what the client sends. Clients should compute it from the file, as the entitysdk helper does.

## Follow-ups

- entitysdk: `SpikeReportFile` model, and a helper that reads a spike file, creates the entity with its metadata and uploads the file. It computes the per-population counts (spikes and distinct spiking nodes) in one chunked pass over `spikes/<population>/node_ids`, so the cost stays one read of the file.
- obi-one: a stimulus block that replays the spikes of a `SpikeReportFile`.
