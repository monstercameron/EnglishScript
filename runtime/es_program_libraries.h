#ifndef ES_PROGRAM_LIBRARIES_H
#define ES_PROGRAM_LIBRARIES_H

#include "es_program.h"

void es_libraries_args(int argc, char **argv);
void es_libraries_init(void);

void es_rng_seed_num(esv seed);
void es_rng_seed_text(esv text);
esv es_rng_draw_int(esv lo, esv hi);
esv es_rng_draw_chance(void);
esv es_rng_pick(esv list);
esv es_rng_shuffle(esv list);

esv es_sys_cli_args(void);
esv es_sys_current_folder(void);
esv es_sys_env(esv key);
esv es_sys_parent_folder(esv target);
esv es_sys_filename(esv target);
esv es_sys_file_stem(esv target);
esv es_sys_file_extension(esv target);
esv es_sys_path_join(esv leaf, esv folder);
esv es_sys_base64(esv content);
esv es_sys_decoded_base64(esv content);
esv es_sys_sha256(esv content);

esv es_dyn_position(esv start, esv vel, esv acc, esv dur);
esv es_dyn_velocity(esv start, esv acc, esv dur);
esv es_dyn_crossing(esv boundary, esv start, esv vel, esv acc, esv dur);

#endif
