// Invoked by check.py --dawn. Leave stdout for Dawn’s shader dumps.
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const pkg = process.argv[2];
const { name, version } = JSON.parse(readFileSync(join(pkg, 'package.json'), 'utf8'));
if (name !== 'webgpu' || version !== '0.6.2') {
  throw new Error(`expected webgpu@0.6.2, got ${name}@${version}`);
}
const { create, globals } = await import(pathToFileURL(join(pkg, 'index.js')));
const { GPUBufferUsage: usage, GPUMapMode } = globals;
const gpu = create(['backend=vulkan', 'enable-dawn-features=dump_shaders']);
const adapter = await gpu.requestAdapter();
if (!adapter) throw new Error('Dawn found no Vulkan adapter');
const { vendor, architecture, device, description, isFallbackAdapter } = adapter.info;
console.error(process.version, `${name}@${version}`, 'Dawn Vulkan',
              { vendor, architecture, device, description, isFallbackAdapter });

const data = readFileSync(0);
const count = data.length / 132;
if (!Number.isInteger(count) || !count) throw new Error('invalid input buffer size');
const size = count * 16;
const gpuDevice = await adapter.requestDevice();
try {
  gpuDevice.pushErrorScope('validation');
  const code = readFileSync(new URL('./dot.wgsl', import.meta.url), 'utf8');
  const module = gpuDevice.createShaderModule({ code });
  const input = gpuDevice.createBuffer({
    size: data.length, usage: usage.STORAGE | usage.COPY_DST,
  });
  gpuDevice.queue.writeBuffer(input, 0, data);

  const results = [];
  for (const narrow_control of [0, 1]) {
    const pipeline = await gpuDevice.createComputePipelineAsync({
      layout: 'auto', compute: { module, entryPoint: 'main', constants: { narrow_control } },
    });
    const output = gpuDevice.createBuffer({ size, usage: usage.STORAGE | usage.COPY_SRC });
    const staging = gpuDevice.createBuffer({ size, usage: usage.MAP_READ | usage.COPY_DST });
    const group = gpuDevice.createBindGroup({
      layout: pipeline.getBindGroupLayout(0),
      entries: [
        { binding: 0, resource: { buffer: input } },
        { binding: 1, resource: { buffer: output } },
      ],
    });
    const encoder = gpuDevice.createCommandEncoder();
    const pass = encoder.beginComputePass();
    pass.setPipeline(pipeline);
    pass.setBindGroup(0, group);
    pass.dispatchWorkgroups(count);
    pass.end();
    encoder.copyBufferToBuffer(output, 0, staging, 0, size);
    gpuDevice.queue.submit([encoder.finish()]);
    await staging.mapAsync(GPUMapMode.READ);
    // Copy before unmapping detaches the mapped ArrayBuffer.
    results.push(Buffer.from(new Uint8Array(staging.getMappedRange())));
    staging.unmap();
  }
  const error = await gpuDevice.popErrorScope();
  if (error) throw new Error(error.message);
  writeFileSync(process.argv[3], Buffer.concat(results));
} finally {
  gpuDevice.destroy();
}
